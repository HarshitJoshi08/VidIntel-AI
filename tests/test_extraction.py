"""Generated, temporary media. No database or GPU required."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import cv2

from backend.app.config import Settings
from backend.app.extraction import ExtractionError, _probe, extract_frames
from backend.app.limits import VideoError
from backend.app.staging import MARKER, decoded_stage, recover_decoded

MEDIA = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


class StoredVideoCase(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.settings = Settings(_env_file=None, postgres_password="unused", storage_dir=root)
        self.id = uuid4()
        self.relative = f"videos/{self.id}/original.mp4"
        self.path = root / self.relative
        self.path.parent.mkdir(parents=True)
        self.output = self.settings.thumbnails_dir / str(self.id)

    def extract(self, interval=2):
        return extract_frames(self.settings, self.id, self.relative, interval)


class ExtractionTests(StoredVideoCase):
    def test_recovery_respects_active_and_unowned_entries(self):
        root = self.output.parent
        stage = root / f".{self.id}-abcdefgh"
        stage.mkdir(parents=True)
        frame = stage / "frame_000000.jpg"
        frame.touch()
        with decoded_stage(stage):
            recover_decoded(root, self.id)
            self.assertTrue(frame.exists())
        recover_decoded(root, self.id)
        self.assertTrue(frame.exists())
        (stage / MARKER).write_text(stage.name)
        other = stage / "unknown.txt"
        other.touch()
        recover_decoded(root, self.id)
        self.assertTrue(frame.exists())
        self.assertTrue(other.exists())
        other.unlink()
        recover_decoded(root, uuid4())
        self.assertTrue(frame.exists())
        self.output.mkdir()
        published = self.output / frame.name
        published.touch()
        recover_decoded(root, self.id)
        self.assertFalse(stage.exists())
        self.assertTrue(published.exists())

    def test_invalid_inputs(self):
        for interval in (0, -1, float("nan"), float("inf")):
            with self.assertRaisesRegex(ExtractionError, "invalid_interval"):
                self.extract(interval)
        with self.assertRaisesRegex(ExtractionError, "missing_original"):
            self.extract()
        with self.assertRaisesRegex(ExtractionError, "unsafe_path"):
            extract_frames(self.settings, self.id, "../original.mp4", 2)

    def test_link_escape(self):
        outside = self.settings.storage_dir / "other.mp4"
        outside.touch()
        try:
            self.path.symlink_to(outside)
        except OSError:
            self.skipTest("Creating symlinks requires OS permission")
        with self.assertRaisesRegex(ExtractionError, "unsafe_path"):
            self.extract()

        root = self.output.parent
        stage = root / f".{self.id}-abcdefgh"
        stage.mkdir(parents=True)
        (stage / MARKER).write_text(stage.name)
        link = stage / "frame_000000.jpg"
        link.symlink_to(outside)
        recover_decoded(root, self.id)
        self.assertTrue(link.is_symlink())
        self.assertTrue(outside.exists())
        link.unlink()
        target = self.settings.storage_dir / "external"
        stage.rename(target)
        stage.symlink_to(target, target_is_directory=True)
        recover_decoded(root, self.id)
        self.assertTrue((target / MARKER).exists())

    def test_unknown_fps_and_missing_metadata(self):
        stream = dict(width=20, height=10, duration="1")
        with patch("backend.app.extraction.subprocess.run") as run:
            for rate in ("0/0", "0/1", "N/A", None):
                stream["avg_frame_rate"] = rate
                run.return_value.stdout = json.dumps({"streams": [stream]})
                self.assertEqual(_probe(self.path), (1, None, 20, 10, None))
            run.return_value.stdout = '{"streams":[]}'
            with self.assertRaisesRegex(ExtractionError, "unreadable_metadata"):
                _probe(self.path)

    def test_timeout_kills_decoder_and_cleans_stage(self):
        self.path.write_bytes(b"original")
        with (
            patch("backend.app.extraction._probe", return_value=(5, None, 640, 360, None)),
            patch("backend.app.extraction.subprocess.Popen") as popen,
            patch("backend.app.limits.monotonic", side_effect=[0, 0, 0, 0, 999999]),
            self.assertRaisesRegex(VideoError, "processing_timeout"),
        ):
            proc = popen.return_value.__enter__.return_value
            proc.poll.return_value = None
            proc.stderr = []
            self.extract()
        proc.kill.assert_called_once()
        self.assertFalse(list(self.output.parent.iterdir()))
        self.assertEqual(self.path.read_bytes(), b"original")

    def test_empty_decode(self):
        self.path.touch()
        with (
            patch("backend.app.extraction._probe", return_value=(5, None, 640, 360, None)),
            patch("backend.app.extraction.subprocess.Popen") as popen,
            self.assertRaisesRegex(ExtractionError, "no_readable_frames"),
        ):
            proc = popen.return_value.__enter__.return_value
            proc.stderr = []
            proc.wait.return_value = 0
            self.extract()
        proc.wait.assert_called_once()
        self.assertFalse(self.output.exists())

    def test_decode_failure_cleans_partial_files(self):
        self.path.write_bytes(b"original")

        def fail(path, stage, step, budget):
            (stage / "frame_000000.jpg").touch()
            raise ExtractionError("decode_failed")

        with (
            patch("backend.app.extraction._probe", return_value=(5, 24, 640, 360, 120)),
            patch("backend.app.extraction._decode", side_effect=fail),
            self.assertRaisesRegex(ExtractionError, "decode_failed"),
        ):
            self.extract()
        self.assertFalse(list(self.output.parent.iterdir()))
        self.assertEqual(self.path.read_bytes(), b"original")


@unittest.skipUnless(MEDIA, "Requires FFmpeg and FFprobe")
class MediaTests(StoredVideoCase):
    def generate(self, *options, webm=False):
        if webm:
            self.relative = self.relative.replace(".mp4", ".webm")
            self.path = self.path.with_suffix(".webm")
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=640x360:rate=24:duration=5",
                *options,
                "-c:v",
                "libvpx" if webm else "mpeg4",
                str(self.path),
            ],
            check=True,
            timeout=30,
        )

    def test_exit_before_publication(self):
        self.generate()
        original = self.path.read_bytes()
        worker = """
import os, sys
from pathlib import Path
from unittest.mock import patch
from uuid import UUID
from backend.app.config import Settings
from backend.app.extraction import extract_frames

root, uid, relative = sys.argv[1:]
settings = Settings(_env_file=None, postgres_password="unused", storage_dir=Path(root))
with patch("backend.app.extraction.cv2.imdecode", side_effect=lambda *_: os._exit(74)):
    extract_frames(settings, UUID(uid), relative, 2)
"""
        child = subprocess.run(
            [
                sys.executable,
                "-c",
                worker,
                str(self.settings.storage_dir),
                str(self.id),
                self.relative,
            ],
            timeout=60,
            check=False,
        )
        self.assertEqual(child.returncode, 74)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.path.read_bytes(), original)
        stages = list(self.output.parent.glob(f".{self.id}-*"))
        self.assertEqual(len(stages), 1)
        stage = stages[0]
        self.assertEqual(len(list(stage.glob("*.jpg"))), 3)
        self.assertFalse((stage / "manifest.json").exists())
        # Only alter this test's temporary files. Retry must ignore the stale stage.
        stale = stage / "frame_000000.jpg"
        self.assertTrue(stale.is_file())
        stale.write_bytes(b"stale")
        result = self.extract()
        self.assertEqual(len(result.frames), 3)
        self.assertTrue((self.output / "manifest.json").is_file())
        self.assertFalse(stage.exists())
        for frame in result.frames:
            self.assertIsNotNone(cv2.imread(str(self.output / frame.filename)))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])

    def test_delayed_mp4_keeps_sampling_grid_and_playback_delay(self):
        self.generate(
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=mono:d=6",
            "-vf",
            "setpts=PTS+12",
            "-fps_mode",
            "passthrough",
            "-c:a",
            "aac",
        )
        result = self.extract()
        self.assertEqual([f.source_index for f in result.frames], [0, 48, 96])
        self.assertEqual([f.timestamp_seconds for f in result.frames], [0.5, 2.5, 4.5])
        manifest = json.loads((self.output / "manifest.json").read_text())
        self.assertEqual([f["timestamp_seconds"] for f in manifest["frames"]], [0.5, 2.5, 4.5])

    def test_mp4_edit_list(self):
        self.generate("-g", "120")
        source = self.path.with_name("uncut.mp4")
        self.path.rename(source)
        # Retain the first packet for decoding but skip it during playback.
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                "0.041667",
                "-i",
                str(source),
                "-c",
                "copy",
                str(self.path),
            ],
            check=True,
            timeout=30,
        )
        self.assertEqual(_probe(self.path)[-1], 120)
        result = self.extract()
        self.assertEqual(result.frame_count, 119)
        self.assertEqual([f.timestamp_seconds for f in result.frames], [0, 2, 4])

    def test_unconfirmed_frame_count(self):
        self.generate()
        with (
            patch("backend.app.extraction._decode", return_value=(119, ())),
            self.assertRaisesRegex(ExtractionError, "incomplete_decode"),
        ):
            self.extract()
        self.assertFalse(self.output.exists())

    def test_truncated_faststart_mp4(self):
        self.generate("-movflags", "+faststart")
        data = self.path.read_bytes()
        self.path.write_bytes(data[: len(data) // 2])
        with self.assertRaises(ExtractionError):
            self.extract()
        self.assertFalse(self.output.exists())

    def test_fractional_interval_uses_first_frame_in_each_bucket(self):
        self.generate()
        data = self.extract(1.1)
        self.assertEqual(
            (data.width, data.height, data.fps, data.duration_seconds), (640, 360, 24, 5)
        )
        self.assertEqual(data.interval_seconds, 1.1)
        self.assertEqual([f.source_index for f in data.frames], [0, 27, 53, 80, 106])
        for i, frame in enumerate(data.frames):
            self.assertAlmostEqual(frame.timestamp_seconds, frame.source_index / 24, delta=1e-6)
            self.assertGreaterEqual(frame.timestamp_seconds, i * 1.1)
            self.assertLess(frame.timestamp_seconds, i * 1.1 + 1 / 24)

    def test_checkpoint(self):
        self.generate()
        result = self.extract()
        self.assertEqual(
            (result.duration_seconds, result.fps, result.frame_count, result.width, result.height),
            (5, 24, 120, 640, 360),
        )
        self.assertEqual(
            [(f.source_index, f.timestamp_seconds) for f in result.frames],
            [(0, 0), (48, 2), (96, 4)],
        )
        manifest = json.loads((self.output / "manifest.json").read_text())
        cap = cv2.VideoCapture(str(self.path))
        try:
            for i, frame in enumerate(manifest["frames"]):
                self.assertEqual(frame["filename"], f"frame_{i:06d}.jpg")
                thumb = cv2.imread(str(self.output / frame["filename"]))
                self.assertEqual(thumb.shape[:2], (180, 320))
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame["source_index"])
                ok, image = cap.read()
                self.assertTrue(ok)
                self.assertLess(cv2.absdiff(thumb, cv2.resize(image, (320, 180))).mean(), 10)
        finally:
            cap.release()
        with self.assertRaisesRegex(ExtractionError, "output_exists"):
            self.extract()
        self.assertEqual(json.loads((self.output / "manifest.json").read_text()), manifest)

    def test_variable_rate(self):
        self.generate("-vf", "select='eq(n,0)+eq(n,15)+eq(n,27)+eq(n,43)'", "-fps_mode", "vfr")
        result = self.extract(0.5)
        times = json.loads(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "V:0",
                    "-show_entries",
                    "frame=best_effort_timestamp_time",
                    "-of",
                    "json",
                    str(self.path),
                ],
                timeout=20,
            )
        )
        actual = [float(f["best_effort_timestamp_time"]) for f in times["frames"]]
        self.assertEqual(actual, [0, 0.625, 1.125, 1.791667])
        self.assertEqual([f.timestamp_seconds for f in result.frames], actual)

    def test_short_webm(self):
        self.generate("-t", "0.25", webm=True)
        result = self.extract()
        self.assertEqual(result.frame_count, 6)
        self.assertEqual([f.timestamp_seconds for f in result.frames], [0])

    def test_rotation(self):
        self.generate("-t", "0.5")
        source = self.path.rename(self.path.with_name("source.mp4"))
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-display_rotation",
                "90",
                "-i",
                str(source),
                "-c",
                "copy",
                str(self.path),
            ],
            check=True,
            timeout=20,
        )
        frame = self.extract().frames[0]
        self.assertEqual(cv2.imread(str(self.output / frame.filename)).shape[:2], (320, 180))

    def test_corrupt(self):
        self.path.write_bytes(b"not a movie")
        with self.assertRaisesRegex(ExtractionError, "unreadable_metadata"):
            self.extract()
        self.assertFalse(self.output.exists())

    def test_limit_cleanup(self):
        self.generate()
        with (
            patch("backend.app.extraction.MAX_SAMPLES", 1),
            self.assertRaisesRegex(ExtractionError, "sample_limit"),
        ):
            self.extract()
        self.assertFalse(list(self.output.parent.iterdir()))
