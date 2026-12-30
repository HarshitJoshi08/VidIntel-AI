"""Upload validation without PostgreSQL or media tools."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.config import Settings
from backend.app.database import get_session
from backend.app.limits import VideoError
from backend.app.main import app


class VideoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        settings = Settings(
            _env_file=None, postgres_password="unused", storage_dir=self.root, max_upload_mb=1
        )
        self.enterContext(patch("backend.app.main.load_settings", return_value=settings))
        self.enterContext(patch("backend.app.main.build_engine"))
        self.enterContext(patch("backend.app.main.build_qdrant_client"))
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.db = self.enterContext(Session())
        self.enterContext(patch.dict(app.dependency_overrides, {get_session: lambda: self.db}))
        self.api = await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
            )
        )

    async def test_rejections(self) -> None:
        for name, mime, data, status in [
            ("file.exe", "video/mp4", b"x", 415),
            ("test.mp4", "text/plain", b"x", 415),
            ("../a.mp4", "video/mp4", b"x", 400),
            ("empty.mp4", "video/mp4", b"", 400),
            ("fake.mp4", "video/mp4", b"not media", 415),
            ("big.mp4", "video/mp4", b"x" * 1_000_001, 413),
            ("huge.mp4", "video/mp4", b"x" * 1_100_000, 413),
        ]:
            with self.subTest(name=name):
                r = await self.api.post("/api/videos", files={"file": (name, data, mime)})
                self.assertEqual(r.status_code, status, r.text)
                self.assertFalse(list((self.root / "videos").glob("*")))

    async def test_multiple_or_misnamed_parts_do_not_touch_storage(self):
        file = ("clip.mp4", b"bytes", "video/mp4")
        for parts in [[("other", file)], [("file", file), ("file", file)]]:
            with self.subTest(fields=[key for key, _ in parts]):
                response = await self.api.post("/api/videos", files=parts)
                self.assertEqual(response.status_code, 400)
                self.assertFalse(self.db.new)
                self.assertFalse((self.root / "videos").exists())

    async def test_cleanup(self) -> None:
        for target, error, status in [
            ("backend.app.videos.shutil.copyfileobj", OSError("private"), 503),
            ("sqlalchemy.orm.Session.flush", SQLAlchemyError("private"), 503),
        ]:
            with (
                patch(target, side_effect=error) as fail,
                patch("backend.app.videos.inspect_media"),
                patch("backend.app.videos.check_media"),
            ):
                r = await self.api.post("/api/videos", files={"file": ("x.mp4", b"x", "video/mp4")})
                fail.assert_called()
                self.assertEqual(r.status_code, status)
                self.assertNotIn("private", r.text)
                self.assertFalse(list((self.root / "videos").iterdir()))

    async def test_listing(self) -> None:
        self.db.scalars = Mock(return_value=[])
        self.assertEqual((await self.api.get("/api/videos")).json(), [])
        self.assertEqual((await self.api.get("/api/videos?limit=101")).status_code, 422)
        self.db.get = Mock(return_value=None)
        self.assertEqual((await self.api.get(f"/api/videos/{uuid4()}")).status_code, 404)

    async def test_chunked_limit(self) -> None:
        async def chunks():
            yield b'--xyz\r\nContent-Disposition: form-data; name="file"; filename="x.mp4"\r\n\r\n'
            for _ in range(17):
                yield b"a" * 65536

        result = await self.api.post(
            "/api/videos",
            headers={"Content-Type": "multipart/form-data; boundary=xyz"},
            content=chunks(),
        )
        self.assertEqual(result.status_code, 413)

    async def test_low_disk_before_copy(self):
        with patch(
            "backend.app.videos.require_space",
            side_effect=VideoError(507, "insufficient_disk_space"),
        ):
            r = await self.api.post("/api/videos", files={"file": ("x.mp4", b"x", "video/mp4")})
        self.assertEqual(r.status_code, 507)
        self.assertEqual(r.json()["detail"], "insufficient_disk_space")
        self.assertFalse(list((self.root / "videos").iterdir()))
        self.assertFalse(self.db.new)

    async def test_rejected_metadata_cleans_original(self):
        def oversized(path, video):
            video.width = video.height = 10000
            video.duration_ms = 1000

        with patch("backend.app.videos.inspect_media", side_effect=oversized):
            r = await self.api.post("/api/videos", files={"file": ("x.mp4", b"x", "video/mp4")})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["detail"], "resolution_limit")
        self.assertFalse(list((self.root / "videos").iterdir()))
        self.assertFalse(self.db.new)

    async def test_browser_origin(self) -> None:
        for origin, status in [("http://127.0.0.1:8000", 400), ("https://example.org", 403)]:
            r = await self.api.post(
                "/api/videos",
                headers={"Origin": origin},
                files={"file": ("x.mp4", b"", "video/mp4")},
            )
            self.assertEqual(r.status_code, status)
