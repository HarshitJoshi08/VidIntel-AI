"""Opt-in PostgreSQL, FFmpeg and Qdrant workflow with a small fake encoder."""

import logging
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.app.config import load_settings
from backend.app.database import build_engine
from backend.app.embeddings import EmbeddingError
from backend.app.frame_index import FrameIndex, IndexFailure
from backend.app.limits import VideoError
from backend.app.main import app
from backend.app.models import Video
from backend.app.processing import process_video
from backend.app.qdrant import build_qdrant_client


def crash_worker():
    """Exit only the dedicated test subprocess after a confirmed batch write."""
    name, root, video_id = sys.argv[1:]
    if not re.fullmatch(r"workflow_[0-9a-f]{32}", name):
        raise ValueError("Expected a test schema")
    settings = load_settings().model_copy(
        update=dict(
            storage_dir=Path(root),
            qdrant_collection=name,
            frame_interval_seconds=1,
            clip_batch_size=2,
        )
    )
    engine = build_engine(settings).execution_options(schema_translate_map={None: name})
    client = build_qdrant_client(settings)
    encoder = Mock()
    encoder.embed_texts.return_value = np.array([[1, 0]], dtype=np.float32)
    encoder.embed_images.return_value = np.eye(2, dtype=np.float32)
    upsert = FrameIndex.upsert

    def interrupt(*args):
        upsert(*args)
        os._exit(73)

    with (
        patch("backend.app.embeddings.get_clip_service", return_value=encoder),
        patch.object(FrameIndex, "upsert", interrupt),
    ):
        process_video(UUID(video_id), engine, settings, client, logging.getLogger("test"))


class ProcessingTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.name = "workflow_" + uuid4().hex
        settings = load_settings().model_copy(
            update={
                "storage_dir": root,
                "qdrant_collection": self.name,
                "frame_interval_seconds": 1,
                "clip_batch_size": 2,
                "search_min_score": 0.23,
            }
        )
        self.enterContext(patch("backend.app.main.load_settings", return_value=settings))
        self.api = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8000"))
        self.client = app.state.qdrant
        engine = app.state.engine.execution_options(schema_translate_map={None: self.name})
        self.enterContext(patch.object(app.state, "engine", engine))
        with engine.begin() as conn:
            conn.execute(CreateSchema(self.name))
            Video.__table__.create(conn)
        self.addCleanup(self.cleanup_schema)
        self.assertFalse(self.client.collection_exists(self.name))
        self.addCleanup(self.cleanup_points)
        self.encoder = Mock()
        self.encoder.embed_texts.return_value = np.array([[1, 0]], dtype=np.float32)
        self.enterContext(
            patch("backend.app.embeddings.get_clip_service", return_value=self.encoder)
        )
        path = root / "clip.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=red:s=160x120:r=5:d=3",
                "-c:v",
                "mpeg4",
                str(path),
            ],
            check=True,
            timeout=20,
        )
        response = self.api.post(
            "/api/videos", files={"file": ("clip.mp4", path.read_bytes(), "video/mp4")}
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.id = response.json()["id"]
        self.url = "/api/videos/" + self.id
        self.process = self.url + "/process"
        self.folder = settings.thumbnails_dir / self.id
        self.original = settings.videos_dir / self.id / "original.mp4"

    def cleanup_schema(self):
        with app.state.engine.begin() as conn:
            Video.__table__.drop(conn)
            conn.execute(DropSchema(self.name))

    def cleanup_points(self):
        if self.client.collection_exists(self.name):
            self.client.delete_collection(self.name)

    def record(self):
        return self.api.get(self.url).json()

    def points(self):
        return self.client.scroll(self.name, limit=10, with_payload=True)[0]

    def verify_recovery(self, original, status, expected_points=3):
        record = self.record()
        self.assertEqual((record["status"], record["processed_frame_count"]), (status, 0))
        self.assertEqual(self.original.read_bytes(), original)
        partial = {p.id for p in self.points()}
        self.assertEqual(len(partial), expected_points)
        query = {"video_id": self.id, "query": "red"}
        hidden = self.api.post("/api/search", json=query)
        self.assertEqual((hidden.status_code, hidden.json()), (200, []))
        self.encoder.embed_images.side_effect = lambda images: np.eye(2, dtype=np.float32)[
            : len(images)
        ]
        response = self.api.post(self.process)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.record()["status"], "completed")
        self.assertEqual(self.record()["processed_frame_count"], 3)
        ids = {p.id for p in self.points()}
        self.assertEqual(len(ids), 3)
        self.assertTrue(partial <= ids)
        restored = self.api.post("/api/search", json=query)
        self.assertEqual(restored.status_code, 200)
        self.assertTrue(restored.json())
        self.assertTrue({row["point_id"] for row in restored.json()} <= ids)
        self.assertEqual(list(self.folder.parent.glob(f".{self.id}-*")), [])
        self.encoder.embed_images.reset_mock()
        self.assertEqual(self.api.post(self.process).status_code, 200)
        self.encoder.embed_images.assert_not_called()
        self.assertEqual({p.id for p in self.points()}, ids)
        self.assertEqual(sorted(p.payload["timestamp_seconds"] for p in self.points()), [0, 1, 2])
        self.assertEqual(self.original.read_bytes(), original)

    def test_worker_exit_after_first_upsert(self):
        original = self.original.read_bytes()
        child = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.path.insert(0,'tests'); from processing_api import crash_worker; crash_worker()",
                self.name,
                str(app.state.settings.storage_dir),
                self.id,
            ],
            timeout=90,
            check=False,
        )
        self.assertEqual(child.returncode, 73)
        self.verify_recovery(original, "processing", 2)

    def test_lost_qdrant_acknowledgement(self):
        original = self.original.read_bytes()
        self.encoder.embed_images.side_effect = lambda images: np.eye(2, dtype=np.float32)[
            : len(images)
        ]
        upsert = self.client.upsert

        def lost_ack(**kwargs):
            result = upsert(**kwargs)
            if len(kwargs["points"]) == 1:
                raise OSError("simulated response loss")
            return result

        with patch.object(self.client, "upsert", side_effect=lost_ack):
            result = self.api.post(self.process)
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.json(), {"detail": "frame_index_failed"})
        self.verify_recovery(original, "failed")

    def test_completion_transaction_rollback(self):
        original = self.original.read_bytes()
        self.encoder.embed_images.side_effect = lambda images: np.eye(2, dtype=np.float32)[
            : len(images)
        ]

        def fail_completion(session, *args):
            if any(
                isinstance(v, Video) and str(v.id) == self.id and v.status == "completed"
                for v in session.dirty
            ):
                raise SQLAlchemyError("simulated write failure")

        event.listen(Session, "before_flush", fail_completion)
        try:
            result = self.api.post(self.process)
        finally:
            event.remove(Session, "before_flush", fail_completion)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("simulated", result.text)
        self.verify_recovery(original, "processing", 3)

    def test_deadline_after_encoding_stops_write_and_allows_retry(self):
        def encode(images):
            clock.return_value = 1000000
            return np.eye(2, dtype=np.float32)[: len(images)]

        self.encoder.embed_images.side_effect = encode
        with patch("backend.app.limits.monotonic", return_value=0) as clock:
            result = self.api.post(self.process)
        self.assertEqual(result.status_code, 503, result.text)
        self.assertEqual(self.record()["status"], "failed")
        self.assertEqual(self.record()["error_code"], "processing_timeout")
        self.assertEqual(self.points(), [])
        self.assertTrue(self.original.is_file())
        self.encoder.embed_images.side_effect = lambda images: np.eye(2, dtype=np.float32)[
            : len(images)
        ]
        self.assertEqual(self.api.post(self.process).status_code, 200)
        self.assertEqual(len(self.points()), 3)
        self.assertIsNone(self.record()["error_code"])

    def test_retry_after_partial_batch(self):
        self.encoder.embed_images.side_effect = [
            np.eye(2, dtype=np.float32),
            EmbeddingError("private"),
        ]
        result = self.api.post(self.process)
        self.assertEqual(result.status_code, 503, result.text)
        self.assertEqual(result.json(), {"detail": "clip_failed"})
        self.assertEqual(self.record()["status"], "failed")
        self.assertEqual(self.record()["error_code"], "clip_failed")
        ids = {point.id for point in self.points()}
        self.assertEqual(len(ids), 2)
        self.encoder.embed_images.side_effect = lambda images: np.eye(2, dtype=np.float32)[
            : len(images)
        ]
        with patch.object(FrameIndex, "prune", side_effect=IndexFailure("private")):
            self.assertEqual(self.api.post(self.process).status_code, 503)
        self.assertEqual(self.record()["processed_frame_count"], 0)
        self.assertEqual(self.record()["error_code"], "frame_index_failed")
        result = self.api.post(self.process)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json(), self.record())
        self.assertEqual(result.json()["status"], "completed")
        self.assertIsNone(result.json()["error_code"])
        self.assertEqual(result.json()["processed_frame_count"], 3)
        points = self.points()
        self.assertEqual(len(points), 3)
        self.assertTrue(ids.issubset({p.id for p in points}))
        self.assertEqual({p.payload["video_id"] for p in points}, {self.id})
        self.assertEqual(sorted(p.payload["timestamp_seconds"] for p in points), [0, 1, 2])
        self.assertEqual(self.api.post(self.process).json(), result.json())
        self.assertEqual(self.encoder.embed_images.call_count, 6)

    def test_failed_partial_index_hidden_until_retry(self):
        self.assertEqual(self.record()["status"], "queued")
        self.encoder.embed_images.side_effect = [
            np.eye(2, dtype=np.float32),
            EmbeddingError("failed"),
        ]
        self.assertEqual(self.api.post(self.process).status_code, 503)
        failed = self.record()
        self.assertEqual((failed["status"], failed["processed_frame_count"]), ("failed", 0))
        partial = {p.id for p in self.points()}
        self.assertEqual(len(partial), 2)
        body = {"query": "a red screen", "video_id": self.id}
        self.assertEqual(self.api.post("/api/search", json=body).json(), [])
        self.assertEqual(self.api.get(self.url + "/thumbnails/0").status_code, 404)
        self.encoder.embed_images.side_effect = lambda images: np.tile(
            np.array([1, 0], dtype=np.float32), (len(images), 1)
        )
        self.assertEqual(self.api.post(self.process).status_code, 200)
        self.assertEqual(self.record()["status"], "completed")
        rows = self.api.post("/api/search", json=body).json()
        self.assertEqual(len(rows), 3)
        ids = {r["point_id"] for r in rows}
        self.assertEqual(len(ids), 3)
        self.assertTrue(partial <= ids)
        self.assertEqual(self.api.get(self.url + "/thumbnails/0").status_code, 200)

    def test_interruption_and_exclusion(self):

        state = app.state

        class Interrupted(BaseException):
            pass

        with patch("backend.app.processing._index", side_effect=Interrupted):
            with self.assertRaises(Interrupted):
                process_video(
                    UUID(self.id), state.engine, state.settings, self.client, state.logger
                )
        self.assertEqual(self.record()["status"], "processing")
        observed = []

        def encode(images):
            # Bypass HTTP admission to exercise the separate PostgreSQL lock.
            with self.assertRaises(VideoError) as busy:
                process_video(
                    UUID(self.id), state.engine, state.settings, self.client, state.logger
                )
            self.assertEqual(busy.exception.status, 409)
            observed.append((self.record()["status"], self.api.post(self.process).status_code))
            return np.eye(2, dtype=np.float32)[: len(images)]

        self.encoder.embed_images.side_effect = encode
        result = self.api.post(self.process)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(observed, [("processing", 409)] * 2)

    def test_invalid_requests_and_missing_source(self):
        self.assertEqual(
            self.api.post(self.process, headers={"Origin": "https://invalid.example"}).status_code,
            403,
        )
        self.assertEqual(self.api.post(f"/api/videos/{uuid4()}/process").status_code, 404)
        self.original.unlink()
        self.assertEqual(self.api.post(self.process).status_code, 422)
        self.assertEqual(self.record()["error_code"], "missing_original")
        self.assertFalse(self.folder.exists())
        self.encoder.embed_images.assert_not_called()

    def test_wrong_manifest_preserved(self):
        self.encoder.embed_texts.side_effect = EmbeddingError("private")
        self.assertEqual(self.api.post(self.process).status_code, 503)
        manifest = self.folder / "manifest.json"
        invalid = manifest.read_text(encoding="utf-8").replace(self.id, str(uuid4()))
        manifest.write_text(invalid, encoding="utf-8")
        self.encoder.embed_texts.side_effect = None
        self.assertEqual(self.api.post(self.process).status_code, 422)
        self.assertEqual(self.record()["error_code"], "invalid_previews")
        self.assertEqual(manifest.read_text(encoding="utf-8"), invalid)
        self.assertEqual(self.points(), [])
        self.encoder.embed_images.assert_not_called()

    def test_search_completed_only(self):
        self.encoder.embed_images.side_effect = [
            np.array([[1, 0], [0.24, np.sqrt(1 - 0.24**2)]], dtype=np.float32),
            np.array([[-1, 0]], dtype=np.float32),
        ]
        self.assertEqual(self.api.post(self.process).status_code, 200)
        body = {"query": "red", "video_id": self.id}
        result = self.api.post("/api/search", json=body)
        self.assertEqual(result.status_code, 200, result.text)
        rows = result.json()
        self.assertEqual([row["timestamp_seconds"] for row in rows], [0, 1])
        strict = self.api.post("/api/search", json={**body, "sensitivity": "strict"})
        self.assertEqual([row["timestamp_seconds"] for row in strict.json()], [0])
        stream = self.api.get(rows[1]["playback_url"], headers={"Range": "bytes=0-31"})
        self.assertEqual(stream.status_code, 206)
        self.assertEqual(stream.content, self.original.read_bytes()[:32])
        url = rows[0]["thumbnail_url"]
        self.assertEqual(self.api.get(url).content, (self.folder / "frame_000000.jpg").read_bytes())
        self.assertEqual(
            self.api.post("/api/search", json={**body, "video_id": str(uuid4())}).json(), []
        )
        table = Video.__table__
        with app.state.engine.begin() as conn:
            conn.execute(
                table.update().where(table.c.id == UUID(self.id)).values(status="processing")
            )
        self.assertEqual(self.api.post("/api/search", json={"query": "red"}).json(), [])
        self.assertEqual(self.api.get(url).status_code, 404)
