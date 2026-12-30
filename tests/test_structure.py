"""Check application startup metadata and Git safety rules."""

import subprocess
import unittest
from pathlib import Path

from backend.app.main import app

ROOT = Path(__file__).resolve().parents[1]


class StructureTests(unittest.TestCase):
    def test_api_schema(self):
        self.assertEqual(app.openapi()["info"]["title"], "VidIntel AI")

    def test_private_paths(self):
        paths = [
            ".env",
            "backend/development.env",
            ".env~",
            "backend/.env.local",
            "frontend/node_modules/react",
            "backend/.venv/pyvenv.cfg",
            ".idea/workspace.xml",
            "logs/app.log",
            "uploads/input.MP4",
            "frames/001.jpg",
            "storage/thumb.png",
            "weights/model.pt",
            "qdrant_storage/meta.json",
            "local.sqlite3",
        ]
        ignored = subprocess.check_output(
            ["git", "check-ignore", "--no-index", "--", *paths], cwd=ROOT, text=True
        )
        self.assertEqual(set(ignored.splitlines()), set(paths))

    def test_no_ignored_files_tracked(self):
        files = subprocess.check_output(
            ["git", "ls-files", "-ci", "--exclude-per-directory=.gitignore"], cwd=ROOT
        )
        self.assertEqual(files, b"")

    def test_password_placeholder(self):
        template = (ROOT / ".env.example").read_text(encoding="utf-8")
        entries = [line for line in template.splitlines() if line.startswith("POSTGRES_PASSWORD=")]
        self.assertTrue(entries == ["POSTGRES_PASSWORD="], "Keep the password placeholder blank")
