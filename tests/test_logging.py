"""Exercise the ASGI stack without external services or model downloads."""

import asyncio
import io
import json
import logging
import secrets
import unittest
from contextlib import redirect_stderr
from datetime import datetime, timedelta
from unittest.mock import patch

from fastapi import FastAPI, Request
from pydantic import ValidationError

from backend.app.config import Settings
from backend.app.main import lifespan
from backend.app.observability import RequestLogging, create_logger, emit


class LoggingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.secret = secrets.token_hex(16)
        self.output = io.StringIO()

        def capture_logger(level):
            # Bind only the application handler to this buffer, leaving asyncio on stderr.
            with redirect_stderr(self.output):
                return create_logger(level)

        self.enterContext(patch("backend.app.main.create_logger", side_effect=capture_logger))
        self.app = FastAPI(lifespan=lifespan)
        self.app.add_middleware(RequestLogging)

        @self.app.get("/item/{name}")
        async def item(request: Request):
            await asyncio.sleep(0)
            return request.state.request_id

        @self.app.get("/fail")
        async def fail():
            raise ValueError(self.secret)

    def configure(self, level="INFO"):
        settings = Settings(_env_file=None, postgres_password=self.secret, log_level=level)
        self.enterContext(patch("backend.app.main.load_settings", return_value=settings))
        return self.app.router.lifespan_context(self.app)

    async def request(self, path):
        messages = []
        secret = self.secret.encode()

        async def send(message):
            messages.append(message)

        async def receive():
            return {"type": "http.request", "body": secret}

        await self.app(
            {
                "type": "http",
                "method": "GET",
                "path": path,
                "query_string": secret,
                "headers": [(b"authorization", secret), (b"x-request-id", secret)],
            },
            receive,
            send,
        )
        start, body = messages
        return start["status"], dict(start["headers"])[b"x-request-id"].decode(), body["body"]

    def test_unregistered_event_and_fields(self):
        with redirect_stderr(self.output):
            logger = create_logger("DEBUG")
        emit(logger, self.secret, token=self.secret)
        emit(logger, "app.started", password=self.secret, route=self.secret, timestamp=self.secret)
        emit(
            logger,
            "processing.failed",
            logging.ERROR,
            video_id="id",
            error_code="processing_timeout",
            exception=self.secret,
            body=object(),
        )
        unknown, start, failure = self.events()
        self.assertEqual(unknown["event"], "unknown_event")
        self.assertEqual(set(start), {"timestamp", "level", "event"})
        self.assertEqual(failure["error_code"], "processing_timeout")
        self.assertEqual(failure["level"], "ERROR")

    def events(self):
        raw = self.output.getvalue()
        self.assertNotIn(self.secret, raw)
        return [json.loads(line) for line in raw.splitlines()]

    async def test_concurrent_ids_and_lifecycle(self):
        async with self.configure():
            results = await asyncio.gather(
                *(self.request("/item/" + self.secret) for _ in range(2))
            )
        first, a, b, last = self.events()
        self.assertEqual((first["event"], last["event"]), ("app.started", "app.stopped"))
        self.assertNotEqual(a["request_id"], b["request_id"])
        self.assertEqual({a["request_id"], b["request_id"]}, {r[1] for r in results})
        for status, request_id, body in results:
            self.assertEqual(status, 200)
            self.assertEqual(request_id, json.loads(body))
        for event in (a, b):
            self.assertEqual(event["route"], "/item/{name}")
            self.assertGreaterEqual(event["duration_ms"], 0)
            self.assertEqual(datetime.fromisoformat(event["timestamp"]).utcoffset(), timedelta())

    async def test_unknown_path(self):
        async with self.configure():
            status, _, _ = await self.request("/" + self.secret)
        self.assertEqual(status, 404)
        self.assertEqual(self.events()[1]["status"], 404)

    async def test_safe_failure_and_level(self):
        async with self.configure("ERROR"):
            await self.request("/openapi.json")
            status, request_id, body = await self.request("/fail")
        self.assertEqual(status, 500)
        self.assertNotIn(self.secret.encode(), body)
        (event,) = self.events()
        self.assertEqual(event["level"], "ERROR")
        self.assertEqual(event["request_id"], request_id)

    def test_invalid_level(self):
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, postgres_password=self.secret, log_level="INVALID")
