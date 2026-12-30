"""Exercise the live application route without network services."""

import json
import unittest
from unittest.mock import AsyncMock, Mock, patch

from backend.app.main import app


class HealthTests(unittest.IsolatedAsyncioTestCase):
    def test_schema(self):
        operation = app.openapi()["paths"]["/api/v1/health"]["get"]
        self.assertIn("200", operation["responses"])

    async def test_liveness(self):
        path = "/api/v1/health"
        scope = {
            "type": "http",
            "method": "GET",
            "path": path,
            "headers": [(b"host", b"localhost")],
            "query_string": b"",
        }
        send = AsyncMock()
        with (
            patch.object(app.state, "logger", Mock(), create=True),
            patch("backend.app.observability.emit") as emit,
        ):
            await app(scope, AsyncMock(), send)

        start, body = [call.args[0] for call in send.await_args_list]
        self.assertEqual(start["status"], 200)
        self.assertEqual(json.loads(body["body"]), {"status": "ok"})
        headers = dict(start["headers"])
        self.assertEqual(headers[b"content-type"], b"application/json")
        self.assertEqual(emit.call_args.kwargs["route"], path)
        self.assertEqual(emit.call_args.kwargs["request_id"], headers[b"x-request-id"].decode())
