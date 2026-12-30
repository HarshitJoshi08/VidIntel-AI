"""Exercise the API with real middleware and no external services."""

import os
import secrets
import unittest
from unittest.mock import patch

import httpx
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from backend.app.config import Settings
from backend.app.main import app


class FoundationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.secret = secrets.token_hex(16)
        self.origin = "http://127.0.0.1:5517"
        self.enterContext(
            patch.dict(
                os.environ,
                {"POSTGRES_PASSWORD": self.secret, "FRONTEND_ORIGIN": self.origin},
                clear=True,
            )
        )
        self.enterContext(patch.dict(Settings.model_config, env_file=None))
        self.engine = self.enterContext(patch("backend.app.main.build_engine")).return_value
        self.qdrant = self.enterContext(patch("backend.app.main.build_qdrant_client")).return_value
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.api = await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
            )
        )

    async def test_health(self) -> None:
        response = await self.api.get("/api/health", headers={"Origin": self.origin})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertEqual(response.headers["access-control-allow-origin"], self.origin)
        self.assertIn("X-Request-ID", response.headers["access-control-expose-headers"])
        self.assertTrue(response.headers["x-request-id"])
        self.engine.connect.assert_not_called()
        self.qdrant.get_collections.assert_not_called()

    async def test_preflight(self) -> None:
        for origin, expected in [(self.origin, 200), ("https://example.org", 400)]:
            response = await self.api.options(
                "/api/health", headers={"Origin": origin, "Access-Control-Request-Method": "GET"}
            )
            self.assertEqual(response.status_code, expected)
            self.assertEqual("access-control-allow-origin" in response.headers, expected == 200)

    async def test_safe_errors(self) -> None:
        for error, status in [
            (HTTPException(400, self.secret), 400),
            (RequestValidationError([{"input": self.secret}]), 422),
            (RuntimeError(self.secret), 500),
        ]:
            with (
                patch("backend.app.api.probe_services", side_effect=error),
                self.assertLogs(app.state.logger, level="INFO") as logs,
            ):
                response = await self.api.get("/api/v1/ready", headers={"Origin": self.origin})
            self.assertEqual(response.status_code, status)
            self.assertNotIn(self.secret, response.text)
            self.assertNotIn(self.secret, str(logs.output))
            self.assertEqual(response.headers["access-control-allow-origin"], self.origin)
            self.assertTrue(response.headers["x-request-id"])

    async def test_local_authorities(self):
        for host in ("localhost", "LOCALHOST:8000", "127.0.0.1:8000", "[::1]:8000"):
            response = await self.api.get("/api/health", headers={"Host": host})
            self.assertEqual(response.status_code, 200)
        for host in (
            "outside.example",
            "localhost.example",
            "localhost:65536",
            "127.0.0.1:0",
            "localhost:bad",
        ):
            response = await self.api.get(
                "/api/health", headers={"Host": host, "Origin": f"http://{host}"}
            )
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json(), {"detail": "Invalid host"})
            self.assertTrue(response.headers["x-request-id"])
            self.assertNotIn("access-control-allow-origin", response.headers)

    async def test_ambiguous_headers(self):
        for key, value, status in (("Host", "localhost", 400), ("Origin", self.origin, 403)):
            response = await self.api.get("/api/health", headers=[(key, value), (key, value)])
            self.assertEqual(response.status_code, status)
        request = self.api.build_request("GET", "/api/health")
        del request.headers["host"]
        self.assertEqual((await self.api.send(request)).status_code, 400)

    async def test_origin_checked_before_routing(self):
        for origin in ("null", "http://localhost:5174", "https://example.org"):
            for method, path in (
                ("GET", "/api/videos"),
                ("POST", "/api/search"),
                ("POST", "/api/videos"),
                ("HEAD", "/api/health"),
            ):
                response = await self.api.request(method, path, headers={"Origin": origin})
                self.assertEqual(response.status_code, 403)
                self.assertNotIn("access-control-allow-origin", response.headers)

    async def test_same_origin_and_preflight(self):
        response = await self.api.get("/api/health", headers={"Origin": "http://127.0.0.1:8000"})
        self.assertEqual(response.status_code, 200)
        response = await self.api.options(
            "/api/videos",
            headers={
                "Host": "outside.example",
                "Origin": self.origin,
                "Access-Control-Request-Method": "POST",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("access-control-allow-origin", response.headers)

    def test_invalid_origins(self) -> None:
        for origin in (
            "*",
            "ftp://example.org",
            "https://outside.example",
            "http://user:pass@host",
            "http://host/path",
            "http://host?key=value",
            "http://host#fragment",
        ):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                Settings(frontend_origin=origin)
