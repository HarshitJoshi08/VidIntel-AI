"""Opt-in PostgreSQL writes inside a rolled-back outer transaction."""

import unittest

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config import load_settings
from backend.app.database import build_engine
from backend.app.models import Video


def sample() -> Video:
    return Video.for_upload(
        "mp4",
        original_filename="holiday.mp4",
        mime_type="video/mp4",
        file_size_bytes=12345,
        duration_ms=5010,
        width=1920,
        height=1080,
        sampling_interval_seconds=2.0,
    )


class PersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        engine = build_engine(load_settings())
        self.addCleanup(engine.dispose)
        self.connection = engine.connect()
        self.addCleanup(self.connection.close)
        transaction = self.connection.begin()
        self.addCleanup(transaction.rollback)

    def session(self) -> Session:
        return Session(self.connection, join_transaction_mode="create_savepoint")

    def test_round_trip(self) -> None:
        video, other = sample(), sample()
        other.fps = 29.97
        key = video.id
        with self.session() as session, session.begin():
            session.add_all([video, other])
            session.flush()
            self.assertNotEqual(video.storage_path, other.storage_path)
            self.assertEqual(video.storage_path, video.relative_path)
            self.assertIsNone(video.fps)
            self.assertIsNotNone(video.uploaded_at.tzinfo)
            initial = video.updated_at
        with self.session() as session, session.begin():
            row = session.get_one(Video, key)
            self.assertEqual((row.status, row.processed_frame_count), ("queued", 0))
            row.status = "processing"
            session.flush()
            session.refresh(row)
            self.assertGreater(row.updated_at, initial)
            row.status, row.processed_frame_count = "completed", 3
        with self.session() as session:
            row = session.get_one(Video, key)
            self.assertEqual((row.status, row.processed_frame_count), ("completed", 3))

    def test_constraints(self) -> None:
        for field, value in [
            ("status", "unknown"),
            ("status", "failed"),
            ("error_code", "decode_failed"),
            ("processed_frame_count", -1),
            ("duration_ms", 0),
            ("file_size_bytes", 0),
            ("stored_filename", "../bad.mp4"),
            ("fps", float("nan")),
            ("sampling_interval_seconds", float("inf")),
            ("width", 0),
            ("height", -1),
        ]:
            with self.subTest(field=field), self.session() as session:
                row = sample()
                setattr(row, field, value)
                session.add(row)
                with self.assertRaises(IntegrityError):
                    session.flush()

    def test_failure(self) -> None:
        row = sample()
        row.status, row.error_code = "failed", "decode_failed"
        with self.session() as session:
            session.add(row)
            session.flush()
            session.refresh(row)
            self.assertEqual(row.error_code, "decode_failed")
