"""Hold one request open with events, never timing sleeps or production data."""

import asyncio
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from starlette.requests import ClientDisconnect

from backend.app.config import Settings
from backend.app.database import get_session
from backend.app.limits import VideoError
from backend.app.main import app


class ConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        settings = Settings(_env_file=None, postgres_password="unused", storage_dir=root)
        self.enterContext(patch("backend.app.main.load_settings", return_value=settings))
        self.enterContext(patch("backend.app.main.build_engine"))
        self.enterContext(patch("backend.app.main.build_qdrant_client"))
        self.enterContext(patch.dict(app.dependency_overrides, {get_session: lambda: Mock()}))
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000", timeout=5
            )
        )

    async def test_upload_rejected_before_read_and_released_on_cancellation(self):
        entered = asyncio.Event()
        consumed = False

        async def hold():
            yield b'--xyz\r\nContent-Disposition: form-data; name="file"; filename="a.mp4"\r\n\r\na'
            entered.set()
            await asyncio.Event().wait()

        async def extra():
            nonlocal consumed
            consumed = True
            yield b"--xyz--\r\n"

        headers = {"Content-Type": "multipart/form-data; boundary=xyz"}
        post = self.client.post
        first = asyncio.create_task(post("/api/videos", headers=headers, content=hold()))
        try:
            await asyncio.wait_for(entered.wait(), 5)
            result = await asyncio.wait_for(
                post("/api/videos", headers=headers, content=extra()), 5
            )
            self.assertEqual(result.status_code, 429)
            self.assertFalse(consumed)
            self.assertEqual((await self.client.get("/api/health")).status_code, 200)
            with patch("backend.app.search._candidates", return_value=(512, [])):
                self.assertEqual(
                    (await post("/api/search", json={"query": "tree"})).status_code, 200
                )
        finally:
            first.cancel()
            await asyncio.gather(first, return_exceptions=True)
        self.assertEqual((await post("/api/videos")).status_code, 415)

        async def interrupted():
            yield b'--xyz\r\nContent-Disposition: form-data; name="file"; filename="a.mp4"\r\n\r\na'
            raise ClientDisconnect()

        result = await self.client.post(
            "/api/videos",
            headers={"Content-Type": "multipart/form-data; boundary=xyz"},
            content=interrupted(),
        )
        self.assertEqual(result.status_code, 400)
        self.assertEqual(result.json()["detail"], "Upload interrupted.")
        self.assertEqual((await self.client.post("/api/videos")).status_code, 415)

    async def test_search_releases_after_failure(self):
        entered = threading.Event()
        release = threading.Event()

        def candidates(*args):
            if not entered.is_set():
                entered.set()
                if not release.wait(10):
                    raise TimeoutError
                raise VideoError(503, "Text embedding unavailable.")
            return 512, []

        async def search():
            return await self.client.post(
                "/api/search",
                json={"query": "tree"},
                headers={"Origin": app.state.settings.frontend_origin},
            )

        with patch("backend.app.search._candidates", side_effect=candidates) as mock:
            first = asyncio.create_task(search())
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 5))
                result = await asyncio.wait_for(search(), 5)
                self.assertEqual(result.status_code, 429)
                self.assertEqual(result.headers["retry-after"], "1")
                self.assertIn("x-request-id", result.headers)
                self.assertEqual(
                    result.headers["access-control-allow-origin"],
                    app.state.settings.frontend_origin,
                )
                self.assertEqual(mock.call_count, 1)
                self.assertEqual((await self.client.get("/api/health")).status_code, 200)
            finally:
                release.set()
                response = await first
            self.assertEqual(response.status_code, 503)
            self.assertEqual((await search()).status_code, 200)

    async def test_processor_busy_before_second_database_call(self):
        entered = threading.Event()
        release = threading.Event()

        def process(*args):
            if not entered.is_set():
                entered.set()
                if not release.wait(10):
                    raise TimeoutError
            raise VideoError(404, "Video not found.")

        url = f"/api/videos/{uuid4()}/process"
        with patch("backend.app.videos.process_video", side_effect=process) as mock:
            first = asyncio.create_task(self.client.post(url))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 5))
                for endpoint in [url, f"/api/videos/{uuid4()}/process"]:
                    self.assertEqual(
                        (await asyncio.wait_for(self.client.post(endpoint), 5)).status_code, 409
                    )
                self.assertEqual(mock.call_count, 1)
            finally:
                release.set()
                await first
            self.assertEqual((await self.client.post(url)).status_code, 404)
