"""Check the HTTP contract with isolated database clients."""

import unittest
from unittest.mock import MagicMock, patch

import httpx
from qdrant_client.http.exceptions import ResponseHandlingException
from sqlalchemy.exc import SQLAlchemyError

from backend.app.main import app


class ReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        for name in ("engine", "qdrant", "logger"):
            self.enterContext(patch.object(app.state, name, MagicMock(), create=True))
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
            )
        )

    async def test_availability_matrix(self):
        for pg, qd in [(True, True), (False, True), (True, False), (False, False)]:
            with self.subTest(postgres=pg, qdrant=qd):
                connect = app.state.engine.connect
                connect.side_effect = None if pg else SQLAlchemyError("private-pg")
                connect.return_value.__enter__.return_value.scalar.return_value = 1
                probe = app.state.qdrant.get_collections
                probe.reset_mock()
                probe.side_effect = (
                    None if qd else ResponseHandlingException(TimeoutError("private-qd"))
                )
                result = await self.client.get("/api/v1/ready")
                probe.assert_called_once_with()
                self.assertEqual(result.status_code, 200 if pg and qd else 503)
                self.assertEqual(result.json(), {"ready": pg and qd, "postgres": pg, "qdrant": qd})
                self.assertEqual(result.headers["cache-control"], "no-store")
                self.assertTrue(result.headers["x-request-id"])
                self.assertNotIn("private-", str(app.state.logger.mock_calls))

    async def test_failed_query_releases_connection(self):
        context = app.state.engine.connect.return_value
        context.__enter__.return_value.scalar.side_effect = SQLAlchemyError("failed")
        result = await self.client.get("/api/v1/ready")
        self.assertEqual(result.status_code, 503)
        context.__exit__.assert_called_once()

    async def test_liveness_skips_dependencies(self):
        result = await self.client.get("/api/v1/health")
        self.assertEqual(result.status_code, 200)
        app.state.engine.connect.assert_not_called()
        app.state.qdrant.get_collections.assert_not_called()

    def test_schema(self):
        responses = app.openapi()["paths"]["/api/v1/ready"]["get"]["responses"]
        for status in ("200", "503"):
            self.assertIn("application/json", responses[status]["content"])
