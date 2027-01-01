"""Upload validation without PostgreSQL or media tools."""

import unittest
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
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
from backend.app.videos import _upload_outcome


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

    def test_upload_outcome_requires_consistent_evidence(self):
        uid = uuid4()
        for status, saved, expected in [
            ("committed", uid, "committed"),
            ("aborted", None, "aborted"),
            ("aborted", uid, "unknown"),
            ("committed", None, "unknown"),
            ("committed", uuid4(), "unknown"),
            ("in progress", None, "unknown"),
            (None, None, "unknown"),
        ]:
            with self.subTest(status=status, saved=saved):
                engine = Mock()
                conn = Mock()
                engine.connect.return_value = nullcontext(conn)
                conn.scalar.side_effect = [status, saved]
                self.assertEqual(_upload_outcome(engine, "42", uid), expected)

    def test_upload_outcome_connection_error(self):
        engine = Mock()
        engine.connect.side_effect = SQLAlchemyError("private")
        self.assertEqual(_upload_outcome(engine, "42", uuid4()), "unknown")

    async def test_commit_exception_preserves_unconfirmed_files(self):
        @contextmanager
        def transaction():
            yield
            raise SQLAlchemyError("private")

        def fill(video):
            video.duration_ms = 1000
            video.width = video.height = 160
            video.uploaded_at = video.created_at = video.updated_at = datetime.now(timezone.utc)
            video.status = "queued"
            video.processed_frame_count = 0

        for outcome, status in [("committed", 201), ("aborted", 503), ("unknown", 503)]:
            with (
                self.subTest(outcome=outcome),
                patch.object(self.db, "begin", transaction),
                patch.object(self.db, "add", side_effect=fill) as add,
                patch.object(self.db, "execute") as execute,
                patch("backend.app.videos.inspect_media"),
                patch("backend.app.videos.check_media"),
                patch("backend.app.videos._upload_outcome", return_value=outcome) as reconcile,
            ):
                execute.return_value.scalar_one.return_value = "42"
                r = await self.api.post("/api/videos", files={"file": ("x.mp4", b"x", "video/mp4")})
                self.assertEqual(r.status_code, status)
                self.assertNotIn("private", r.text)
                add.assert_called_once()
                video = add.call_args.args[0]
                reconcile.assert_called_once_with(app.state.engine, "42", video.id)
                path = self.root / video.relative_path
                if outcome == "aborted":
                    self.assertFalse(path.parent.exists())
                else:
                    self.assertEqual(path.read_bytes(), b"x")
                if outcome == "committed":
                    self.assertEqual(r.json()["id"], str(video.id))
                if outcome == "unknown":
                    self.assertIn("before retrying", r.json()["detail"])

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
