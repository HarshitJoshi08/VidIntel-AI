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

    def test_duplicate_window(self):
        key = "SEARCH_DUPLICATE_WINDOW_SECONDS"
        self.assertEqual(Settings(postgres_password=self.secret).search_duplicate_window_seconds, 0)
        for value in ("0", "0.5", "1"):
            os.environ[key] = value
            settings = Settings(postgres_password=self.secret)
            self.assertEqual(settings.search_duplicate_window_seconds, float(value))
        for value in ("-1", "nan", "inf", "invalid"):
            os.environ[key] = value
            with self.subTest(value=value), self.assertRaises(ValidationError):
                Settings(postgres_password=self.secret)

    def test_fixed_sampling(self):
        settings = Settings(postgres_password=self.secret, frame_interval_seconds=0.75)
        self.assertFalse(settings.adaptive_sampling)
        self.assertEqual(settings.upload_interval(12_000), 0.75)

    def test_adaptive_sampling(self):
        os.environ["ADAPTIVE_SAMPLING"] = "true"
        settings = Settings(postgres_password=self.secret)
        for ms, expected in [
            (1, 1),
            (12_000, 1),
            (10_000_000, 1),
            (10_000_001, 1.000001),
            (15_000_000, 1.5),
            (20_000_000, 2),
            (604_800_000, 60.48),
        ]:
            with self.subTest(ms=ms):
                interval = settings.upload_interval(ms)
                self.assertEqual(interval, expected)
                step = round(interval * 1_000_000)
                self.assertLessEqual((ms * 1000 + step - 1) // step, 10_000)

    def test_template(self):
        settings = Settings(_env_file=ROOT / ".env.example", postgres_password=self.secret)
        self.assertEqual(settings.videos_dir, ROOT / "storage/videos")
        self.assertEqual(settings.thumbnails_dir, ROOT / "storage/thumbnails")
        self.assertEqual(settings.clip_batch_size, 4)
        self.assertNotIn(self.secret, repr(settings))
        self.assertNotIn("postgres_password", settings.model_dump())

    def test_private_settings_are_omitted(self):
        settings = Settings(
            postgres_password=self.secret, storage_dir=self.secret, clip_cache_dir=self.secret
        )
        for key in ("postgres_password", "storage_dir", "clip_cache_dir", "qdrant_url"):
            self.assertNotIn(key, settings.model_dump())
        self.assertNotIn(self.secret, repr(settings))
        self.assertNotIn(self.secret, settings.model_dump_json())
        self.assertEqual(settings.storage_dir.name, self.secret)

    def test_qdrant_service_origin(self):
        os.environ["POSTGRES_PASSWORD"] = self.secret
        for template in (
            "http://user:{}@localhost",
            "http://localhost/{}",
            "http://localhost/?token={}",
            "http://localhost/#{}",
        ):
            os.environ["QDRANT_URL"] = template.format(self.secret)
            with self.assertRaisesRegex(RuntimeError, "QDRANT_URL") as caught:
                load_settings()
            self.assertNotIn(self.secret, str(caught.exception))
        os.environ["QDRANT_URL"] = "http://127.0.0.1:6333"
        self.assertEqual(load_settings().qdrant_url.port, 6333)

    def test_unknown_dotenv_key_is_private(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text(f"PRIVATE_{self.secret}=unused", encoding="utf-8")
            os.environ["POSTGRES_PASSWORD"] = self.secret
            with (
                patch.dict(Settings.model_config, env_file=path),
                self.assertRaisesRegex(RuntimeError, "unknown setting") as caught,
            ):
                load_settings()
            self.assertNotIn(self.secret, str(caught.exception).lower())

    def test_directory_error_is_private(self):
        os.environ["POSTGRES_PASSWORD"] = self.secret
        with (
            patch.object(Path, "expanduser", side_effect=OSError(self.secret)),
            self.assertRaisesRegex(RuntimeError, "STORAGE_DIR") as caught,
        ):
            load_settings()
        self.assertNotIn(self.secret, str(caught.exception))

    def test_configuration_read_error_is_private(self):
        with (
            patch("backend.app.config.Settings", side_effect=PermissionError(self.secret)),
            self.assertRaisesRegex(RuntimeError, "Cannot read configuration") as caught,
        ):
            load_settings()
        self.assertNotIn(self.secret, str(caught.exception))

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
