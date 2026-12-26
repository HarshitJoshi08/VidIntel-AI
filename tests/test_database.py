"""Database lifecycle and failure handling without a running server."""

import io
import secrets
import unittest
from contextlib import contextmanager, redirect_stderr
from unittest.mock import Mock, patch

from fastapi import FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.config import Settings
from backend.app.database import build_engine, get_session
from backend.app.main import lifespan
from scripts import check_postgres


class DatabaseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.secret = secrets.token_hex(12) + "@:/#%"
        self.settings = Settings(_env_file=None, postgres_password=self.secret)

    def test_lazy_pool_and_password(self):
        engine = build_engine(self.settings)
        self.addCleanup(engine.dispose)
        self.assertEqual(engine.url.drivername, "postgresql+psycopg")
        self.assertEqual(engine.url.password, self.secret)
        self.assertNotIn(self.secret, repr(engine))
        self.assertEqual(engine.pool.checkedin(), 0)
        self.assertEqual(engine.pool.checkedout(), 0)

    async def test_shutdown(self):
        app = FastAPI()
        with (
            patch("backend.app.main.load_settings", return_value=self.settings),
            patch("backend.app.main.build_engine") as build,
        ):
            async with lifespan(app):
                self.assertIs(app.state.engine, build.return_value)
                build.return_value.dispose.assert_not_called()
            build.return_value.dispose.assert_called_once_with()

    def test_uncommitted_changes_rolled_back(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        request = Mock()
        request.app.state.engine = engine
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE sample (id INTEGER)"))
        with self.assertRaises(ValueError), contextmanager(get_session)(request) as session:
            session.execute(text("INSERT INTO sample VALUES (1)"))
            raise ValueError
        self.assertFalse(session.in_transaction())
        with contextmanager(get_session)(request) as session:
            self.assertEqual(session.scalar(text("SELECT count(*) FROM sample")), 0)

    def test_safe_connection_failure(self):
        with (
            patch.object(check_postgres, "load_settings", return_value=self.settings),
            patch.object(check_postgres, "build_engine") as build,
            patch.object(check_postgres, "Session") as factory,
            redirect_stderr(io.StringIO()) as output,
        ):
            factory.return_value.__enter__.return_value.scalar.side_effect = SQLAlchemyError(
                self.secret
            )
            self.assertEqual(check_postgres.main(), 1)
            self.assertNotIn(self.secret, output.getvalue())
            build.return_value.dispose.assert_called_once_with()
