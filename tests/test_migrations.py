"""Check the migration contract without a database or local credentials."""

import io
import unittest
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.output = io.StringIO()
        self.config = Config(
            Path(__file__).resolve().parents[1] / "alembic.ini", output_buffer=self.output
        )

    def test_history(self):
        scripts = ScriptDirectory.from_config(self.config)
        self.assertEqual(scripts.get_bases(), ["0001_baseline"])
        self.assertEqual(len(scripts.get_heads()), 1)
        self.assertIsNone(self.config.get_main_option("sqlalchemy.url"))

    def test_offline_baseline(self):
        with patch("backend.app.config.load_settings", side_effect=AssertionError):
            command.upgrade(self.config, "0001_baseline", sql=True)
        sql = self.output.getvalue()
        self.assertIn("CREATE TABLE alembic_version", sql)
        self.assertEqual(sql.count("CREATE TABLE"), 1)
        self.assertIn("INSERT INTO alembic_version", sql)

    def test_offline_rollback(self):
        command.downgrade(self.config, "0001_baseline:base", sql=True)
        self.assertIn("DELETE FROM alembic_version", self.output.getvalue())

    def test_video_upgrade(self) -> None:
        command.upgrade(self.config, "0001_baseline:0002_videos", sql=True)
        sql = self.output.getvalue()
        self.assertIn("CREATE TABLE videos", sql)
        self.assertIn("CREATE TRIGGER videos_updated_at", sql)
        self.assertNotIn("DROP ", sql)

    def test_video_path(self) -> None:
        from backend.app.models import Video

        row = Video.for_upload("mp4", original_filename=r"..\private.mp4")
        self.assertEqual(row.id.version, 4)
        self.assertEqual(row.relative_path, f"videos/{row.id}/original.mp4")
        for extension in ("../mp4", "a:b", "mp4.exe", "", "mp4\\file"):
            with self.assertRaises(ValueError):
                Video.for_upload(extension)
