"""Configuration checks independent of local credentials and services."""

import os
import secrets
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import ValidationError

from backend.app.config import ROOT, Settings, load_settings
from backend.app.main import app


class ConfigTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.secret = secrets.token_hex(16)
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.dict(Settings.model_config, env_file=None))

    def test_template(self):
        settings = Settings(_env_file=ROOT / ".env.example", postgres_password=self.secret)
        self.assertEqual(settings.videos_dir, ROOT / "storage/videos")
        self.assertEqual(settings.thumbnails_dir, ROOT / "storage/thumbnails")
        self.assertEqual(settings.clip_batch_size, 4)
        self.assertNotIn(self.secret, repr(settings))
        self.assertNotIn("postgres_password", settings.model_dump())

    def test_source_priority(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text("POSTGRES_PORT=5555\nCLIP_DEVICE=cpu", encoding="utf-8-sig")
            os.environ.update(POSTGRES_PORT="5433", POSTGRES_PASSWORD=self.secret)
            settings = Settings(_env_file=path)
            self.assertEqual(settings.postgres_port, 5433)
            self.assertEqual(settings.clip_device, "cpu")

    def test_reject_invalid_values(self):
        for key, value in [
            ("postgres_port", 65536),
            ("qdrant_url", "ftp://localhost"),
            ("clip_batch_size", 9),
            ("clip_device", "cuda:1"),
            ("clip_model", "other"),
            ("max_upload_mb", 0),
            ("frame_interval_seconds", "inf"),
            ("frame_interval_seconds", -1),
            ("storage_dir", ""),
            ("storage_dir", "."),
        ]:
            with self.subTest(key=key), self.assertRaises(ValidationError):
                Settings(postgres_password=self.secret, **{key: value})

    def test_extraction_interval_limits(self):
        for value in (1e-7, 1e10):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                Settings(postgres_password=self.secret, frame_interval_seconds=value)
        for value in (1e-6, 1e9):
            settings = Settings(postgres_password=self.secret, frame_interval_seconds=value)
            self.assertEqual(settings.frame_interval_seconds, value)

    def test_safe_errors(self):
        os.environ.update(POSTGRES_PASSWORD=self.secret, POSTGRES_PORT=self.secret)
        with self.assertRaisesRegex(RuntimeError, "POSTGRES_PORT") as caught:
            load_settings()
        self.assertNotIn(self.secret, str(caught.exception))

    async def test_startup(self):
        os.environ["POSTGRES_PASSWORD"] = self.secret
        async with app.router.lifespan_context(app):
            self.assertEqual(app.state.settings.postgres_port, 5432)

    def test_missing_or_blank_password(self):
        for value in [None, "", "   "]:
            if value is not None:
                os.environ["POSTGRES_PASSWORD"] = value
            with self.assertRaisesRegex(RuntimeError, "POSTGRES_PASSWORD"):
                load_settings()
