import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid5

from qdrant_client import models

from backend.app.config import Settings
from backend.app.models import Video
from scripts.check_library import main, report


class LibraryTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.s = Settings(_env_file=None, storage_dir=root, postgres_password="unit")
        self.v = v = Video.for_upload(
            "mp4",
            status="completed",
            processed_frame_count=1,
            width=10,
            height=10,
            duration_ms=1000,
            file_size_bytes=3,
            sampling_interval_seconds=2,
        )
        v.storage_path = v.relative_path
        self.path = root / v.relative_path
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b"abc")
        uid = str(v.id)
        folder = self.s.thumbnails_dir / uid
        folder.mkdir(parents=True)
        name = "frame_000000.jpg"
        self.manifest = folder / "manifest.json"
        self.manifest.write_text(
            json.dumps(
                dict(
                    video_id=uid,
                    width=10,
                    height=10,
                    duration_seconds=1.0,
                    fps=1.0,
                    frame_count=1,
                    interval_seconds=2.0,
                    frames=[dict(source_index=0, timestamp_seconds=0.0, filename=name)],
                )
            )
        )
        (folder / name).write_bytes(b"fixture")
        self.record = SimpleNamespace(
            id=str(uuid5(v.id, "source:0")),
            payload=dict(
                frame_number=0,
                timestamp_seconds=0.0,
                frame_path=f"thumbnails/{uid}/{name}",
                dimension=512,
                model="ViT-B/32",
                video_id=uid,
            ),
        )
        self.c = c = Mock(spec=["collection_exists", "get_collection", "count", "scroll"])
        c.collection_exists.return_value = True
        c.get_collection.return_value.config.params.vectors = models.VectorParams(
            size=512, distance=models.Distance.COSINE
        )
        c.count.return_value.count = 1
        c.scroll.return_value = ([self.record], None)

    def check(self):
        return report(self.s, [self.v], self.c)

    def test_clean_and_paginated(self):
        self.c.scroll.side_effect = [([], self.record.id), ([self.record], None)]
        result = self.check()
        self.assertTrue(result["ok"])
        self.assertEqual(self.c.scroll.call_count, 2)
        self.assertEqual(result["point_count"], 1)
        self.assertEqual(self.path.read_bytes(), b"abc")
        self.assertNotIn(str(self.path), json.dumps(result))

    def test_missing_files(self):
        self.path.unlink()
        self.manifest.unlink()
        issues = self.check()["videos"][0]["issues"]
        self.assertIn("original_unavailable_or_inconsistent", issues)
        self.assertIn("invalid_or_missing_previews", issues)

    def test_same_count_wrong_payload(self):
        self.record.payload["timestamp_seconds"] = 9
        self.assertIn("unexpected_point_or_payload", self.check()["videos"][0]["issues"])

    def test_missing_collection(self):
        self.c.collection_exists.return_value = False
        self.assertIn("collection_missing", self.check()["issues"])
        self.c.scroll.assert_not_called()

    def test_unregistered_entries(self):
        self.c.count.return_value.count = 2
        (self.s.thumbnails_dir / ".stage").mkdir()
        result = self.check()
        self.assertIn("unmatched_points_or_concurrent_changes", result["issues"])
        self.assertIn("thumbnails_unregistered_entries", result["issues"])

    def test_interrupted(self):
        self.v.status = "processing"
        self.assertIn("review_processing_state", self.check()["videos"][0]["issues"])

    def test_error_redacted(self):
        with (
            patch("scripts.check_library.load_settings", side_effect=RuntimeError("private")),
            patch("builtins.print") as output,
        ):
            self.assertEqual(main(), 2)
            self.assertNotIn("private", str(output.call_args))
