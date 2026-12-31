"""Opt-in real FFmpeg and PostgreSQL upload tests with rollback and temporary storage."""

import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import load_settings
from backend.app.database import get_session
from backend.app.main import app
from backend.app.models import Video


class UploadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        settings = load_settings().model_copy(update={"storage_dir": self.root, "max_upload_mb": 1})
        self.enterContext(patch("backend.app.main.load_settings", return_value=settings))
        await self.enterAsyncContext(app.router.lifespan_context(app))
        conn = self.enterContext(app.state.engine.connect())
        tx = conn.begin()
        self.addCleanup(tx.rollback)

        def db():
            with Session(conn, join_transaction_mode="create_savepoint") as session:
                yield session

        self.enterContext(patch.dict(app.dependency_overrides, {get_session: db}))
        self.api = await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
            )
        )
        self.conn = conn

    def clip(self, ext: str) -> bytes:
        path = self.root / f"sample.{ext}"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=red:s=160x120:r=5:d=1",
                "-c:v",
                "mpeg4" if ext == "mp4" else "libvpx",
                str(path),
            ],
            check=True,
            timeout=20,
        )
        return path.read_bytes()

    async def test_rejected_uploads_leave_no_rows_or_files_and_allow_retry(self) -> None:
        clip = self.clip("mp4")
        videos = self.root / "videos"
        ids = select(Video.id)
        before = set(self.conn.scalars(ids))
        for name, body, status in [
            ("sample.exe", clip, 415),
            ("sample.mp4", self.clip("webm"), 415),
            ("sample.mp4", clip[:32], 422),
            ("sample.mp4", clip.ljust(1_000_001, b"\0"), 413),
        ]:
            with self.subTest(name=name, size=len(body), status=status):
                result = await self.api.post(
                    "/api/videos", files={"file": (name, body, "video/mp4")}
                )
                self.assertEqual(result.status_code, status, result.text)
                self.assertEqual(set(self.conn.scalars(ids)), before)
                self.assertFalse(list(videos.glob("*")))

        retry = await self.api.post(
            "/api/videos", files={"file": ("sample.mp4", clip, "video/mp4")}
        )
        self.assertEqual(retry.status_code, 201, retry.text)
        video_id = retry.json()["id"]
        self.assertEqual(set(self.conn.scalars(ids)), before | {UUID(video_id)})
        self.assertEqual((videos / video_id / "original.mp4").read_bytes(), clip)

    async def test_sampling_saved_at_upload(self):
        clip = self.clip("mp4")
        for enabled, expected in [(False, 2.5), (True, 1)]:
            settings = app.state.settings.model_copy(
                update={"adaptive_sampling": enabled, "frame_interval_seconds": 2.5}
            )
            with patch.object(app.state, "settings", settings):
                result = await self.api.post(
                    "/api/videos", files={"file": ("sample.mp4", clip, "video/mp4")}
                )
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(result.json()["sampling_interval_seconds"], expected)
            saved = self.conn.scalar(
                select(Video.sampling_interval_seconds).where(Video.id == UUID(result.json()["id"]))
            )
            self.assertEqual(saved, expected)

    async def test_upload_and_browse(self) -> None:
        for ext in ("mp4", "webm"):
            data = self.clip(ext)
            result = await self.api.post(
                "/api/videos", files={"file": (f"sample.{ext}", data, f"video/{ext}")}
            )
            self.assertEqual(result.status_code, 201, result.text)
            item = result.json()
            self.assertEqual(item["status"], "queued")
            self.assertEqual(item["width"], 160)
            self.assertNotIn("storage_path", item)
            path = self.root / "videos" / item["id"] / f"original.{ext}"
            self.assertEqual(path.read_bytes(), data)
            detail = await self.api.get("/api/videos/" + item["id"])
            self.assertEqual(detail.json(), item)
            listing = await self.api.get("/api/videos")
            self.assertIn(item, listing.json())
            with Session(self.conn, join_transaction_mode="create_savepoint") as db:
                row = db.get_one(Video, UUID(item["id"]))
                self.assertEqual(self.root / row.storage_path, path)
