import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pydantic import ValidationError

from backend.app.config import Settings
from backend.app.extraction import _confirm_mp4_count, _probe
from backend.app.limits import Budget, VideoError, check_media, require_space


class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            _env_file=None,
            postgres_password="unused",
            max_video_seconds=5,
            max_video_pixels=100,
            min_free_disk_mb=1,
            processing_timeout_seconds=10,
        )

    def test_invalid_settings(self):
        for key, value in (
            ("max_video_seconds", 0),
            ("max_video_pixels", 33177601),
            ("processing_timeout_seconds", -1),
            ("min_free_disk_mb", 0),
        ):
            with self.subTest(key=key), self.assertRaises(ValidationError):
                Settings(_env_file=None, postgres_password="unused", **{key: value})

    def test_exact_boundary(self):
        check_media(self.settings, 5000, 10, 10)
        with self.assertRaisesRegex(VideoError, "duration_limit"):
            check_media(self.settings, 5001, 10, 10)
        with self.assertRaisesRegex(VideoError, "resolution_limit"):
            check_media(self.settings, 5000, 10, 11)

    def test_space_reserve(self):
        with patch(
            "backend.app.limits.shutil.disk_usage", return_value=SimpleNamespace(free=1000010)
        ):
            require_space(self.settings, Path.cwd(), 10)
            with self.assertRaisesRegex(VideoError, "insufficient_disk_space"):
                require_space(self.settings, Path.cwd(), 11)
        with patch("backend.app.limits.shutil.disk_usage", side_effect=OSError("private")):
            with self.assertRaisesRegex(VideoError, "^storage_unavailable$"):
                require_space(self.settings, Path.cwd())

    def test_probe_and_recount_share_deadline(self):
        with (
            patch("backend.app.limits.monotonic", side_effect=[0, 2, 9, 10]),
            patch("backend.app.extraction.subprocess.run") as run,
        ):
            budget = Budget(self.settings)
            run.return_value.stdout = (
                b'{"streams":[{"width":1,"height":1}],"format":{"duration":"1"}}'
            )
            _probe(Path("v.mp4"), budget)
            self.assertEqual(run.call_args.kwargs["timeout"], 8)
            run.side_effect = subprocess.TimeoutExpired("ffprobe", 1)
            with self.assertRaisesRegex(VideoError, "processing_timeout"):
                _confirm_mp4_count(Path("v.mp4"), 3, 2, budget)
            self.assertEqual(run.call_args.kwargs["timeout"], 1)
            with self.assertRaisesRegex(VideoError, "processing_timeout"):
                budget.remaining()
