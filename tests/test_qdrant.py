"""Verify client ownership and the read-only probe without external services."""

import io
import secrets
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from fastapi import FastAPI
from qdrant_client.http.exceptions import ResponseHandlingException

from backend.app.config import Settings
from backend.app.main import lifespan
from backend.app.qdrant import build_qdrant_client
from scripts import check_qdrant


class QdrantTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = Settings(
            _env_file=None,
            postgres_password=secrets.token_hex(16),
            qdrant_url="http://127.0.0.1:16333",
        )

    def test_client_configuration(self):
        with patch("backend.app.qdrant.QdrantClient") as factory:
            build_qdrant_client(self.settings)
            factory.assert_called_once_with(
                url="http://127.0.0.1:16333/",
                timeout=5,
                prefer_grpc=False,
                check_compatibility=False,
                trust_env=False,
            )

    async def test_shutdown(self):
        app = FastAPI()
        with (
            patch("backend.app.main.load_settings", return_value=self.settings),
            patch("backend.app.main.build_qdrant_client") as build,
        ):
            async with lifespan(app):
                self.assertIs(app.state.qdrant, build.return_value)
                build.return_value.close.assert_not_called()
            build.return_value.close.assert_called_once_with()

    async def test_failed_startup_releases_engine(self):
        with (
            patch("backend.app.main.load_settings", return_value=self.settings),
            patch("backend.app.main.build_engine") as engine,
            patch("backend.app.main.build_qdrant_client", side_effect=ValueError),
            self.assertRaises(ValueError),
        ):
            async with lifespan(FastAPI()):
                self.fail("Unexpected startup")
        engine.return_value.dispose.assert_called_once_with()

    def test_empty_server(self):
        with (
            patch.object(check_qdrant, "load_settings", return_value=self.settings),
            patch.object(check_qdrant, "build_qdrant_client") as build,
            redirect_stdout(io.StringIO()) as output,
        ):
            build.return_value.get_collections.return_value.collections = []
            self.assertEqual(check_qdrant.main(), 0)
            self.assertIn("collections=0", output.getvalue())
            build.return_value.close.assert_called_once_with()

    def test_safe_failure(self):
        with (
            patch.object(check_qdrant, "load_settings", return_value=self.settings),
            patch.object(check_qdrant, "build_qdrant_client") as build,
            redirect_stderr(io.StringIO()) as output,
        ):
            build.return_value.get_collections.side_effect = ResponseHandlingException(
                TimeoutError("private-detail")
            )
            self.assertEqual(check_qdrant.main(), 1)
            self.assertNotIn("private-detail", output.getvalue())
            build.return_value.close.assert_called_once_with()
