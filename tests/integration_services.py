"""Opt-in, read-only integration checks against configured development services."""

import json
import unittest
from unittest.mock import Mock, patch

import httpx
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text

from backend.app.config import ROOT
from backend.app.main import app
from backend.app.qdrant import build_qdrant_client


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_postgres_revision(self):
        scripts = ScriptDirectory.from_config(Config(ROOT / "alembic.ini"))
        async with app.router.lifespan_context(app):
            with app.state.engine.connect() as connection:
                self.assertEqual(connection.scalar(text("SELECT 1")), 1)
                revisions = MigrationContext.configure(connection).get_current_heads()
                self.assertCountEqual(
                    revisions, scripts.get_heads(), "Check alembic current and heads"
                )
            self.assertEqual(app.state.engine.pool.checkedout(), 0)

    async def test_qdrant_and_shutdown(self):
        def observe_client(settings):
            client = build_qdrant_client(settings)
            client.close = Mock(wraps=client.close)
            return client

        with patch("backend.app.main.build_qdrant_client", side_effect=observe_client):
            async with app.router.lifespan_context(app):
                pool = app.state.engine.pool
                client = app.state.qdrant
                self.assertIsInstance(client.get_collections().collections, list)
                client.close.assert_not_called()
            client.close.assert_called_once_with()
            self.assertIsNot(pool, app.state.engine.pool)

    async def test_api_and_request_ids(self):
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
            ) as api,
        ):
            ids = set()
            for path, expected in (
                ("/api/v1/health", {"status": "ok"}),
                ("/api/v1/ready", {"ready": True, "postgres": True, "qdrant": True}),
            ):
                with self.assertLogs(app.state.logger, level="INFO") as logs:
                    response = await api.get(path)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), expected)
                request_id = response.headers["x-request-id"]
                self.assertRegex(request_id, r"^[0-9a-f]{32}$")
                ids.add(request_id)
                (record,) = logs.records
                event = json.loads(record.getMessage())
                self.assertEqual(event["request_id"], request_id)
                self.assertEqual(event["route"], path)
                self.assertEqual(event["status"], 200)
            self.assertEqual(len(ids), 2)
            self.assertEqual(app.state.engine.pool.checkedout(), 0)
