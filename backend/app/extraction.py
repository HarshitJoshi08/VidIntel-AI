"""Bounded, synchronous thumbnail extraction for immutable local uploads."""

import json
import math
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryFile, mkdtemp
from threading import Timer
from uuid import UUID

import cv2
import numpy as np

from .config import MAX_INTERVAL_SECONDS, MAX_SAMPLES, MIN_INTERVAL_SECONDS, Settings
from .limits import Budget, VideoError, check_media, require_space
from .staging import decoded_stage, recover_decoded

PTS = re.compile(rb"^\[showinfo@(source|sample).*?\bn:\s*\d+\s+pts:\s*(\S+)")


class ExtractionError(Exception):
    """Safe failure code for the local operator."""


@dataclass(frozen=True)
class Frame:
    source_index: int
    timestamp_seconds: float
    filename: str


@dataclass(frozen=True)
class Extraction:
    video_id: str
    duration_seconds: float
    fps: float | None
    frame_count: int
    width: int
    height: int
    interval_seconds: float
    frames: tuple[Frame, ...]


def _input_options(path: Path) -> list[str]:
    return [
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov" if path.suffix == ".mp4" else "matroska",
    ]


def _probe(
    path: Path, budget: Budget | None = None
) -> tuple[float, float | None, int, int, int | None]:
    """Read coded dimensions and optional hints. Count frames during decoding."""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                *_input_options(path),
                "-select_streams",
                "V:0",
                "-show_entries",
                "stream=width,height,avg_frame_rate,nb_frames,duration:format=duration",
                "-of",
                "json",
                str(path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=min(20, budget.remaining()) if budget else 20,
        )
        data = json.loads(result.stdout)
        stream = data["streams"][0]
        width, height = int(stream["width"]), int(stream["height"])
        duration = float(data.get("format", {}).get("duration") or stream["duration"])
        if not math.isfinite(duration) or duration <= 0 or min(width, height) <= 0:
            raise ValueError
        if width * height > 33_177_600:
            raise ExtractionError("resolution_limit")
        count = str(stream.get("nb_frames"))
        try:
            fps = float(Fraction(stream.get("avg_frame_rate", "0/0")))
        except (ValueError, ZeroDivisionError, TypeError, OverflowError):
            fps = 0
        return (
            duration,
            fps if fps > 0 else None,
            width,
            height,
            int(count) if count.isdecimal() else None,
        )
    except subprocess.TimeoutExpired:
        if budget:
            budget.remaining()
        raise VideoError(503, "probe_timeout") from None
    except (subprocess.SubprocessError, ValueError, TypeError, KeyError, IndexError, OverflowError):
        raise ExtractionError("unreadable_metadata") from None


def _confirm_mp4_count(path: Path, declared: int, decoded: int, budget: Budget) -> bool:
    """Verify presentation frames and stored samples separately on mismatch."""

    def counts(*options: str) -> dict:
        with TemporaryFile() as errors:
            result = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    *_input_options(path),
                    "-select_streams",
                    "V:0",
                    *options,
                    "-show_entries",
                    "stream=nb_read_frames,nb_read_packets",
                    "-of",
                    "json",
                    str(path),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=errors,
                check=True,
                timeout=budget.remaining(),
            )
            if errors.tell():
                return {}
        return json.loads(result.stdout)["streams"][0]

    if path.suffix != ".mp4" or not 0 < decoded < declared:
        return False
    try:
        visible = counts("-count_frames", "-count_packets")
        if visible.get("nb_read_frames") != str(decoded):
            return False
        if visible.get("nb_read_packets") == str(declared):
            return True
        # An edit list can also hide packets from the default demuxer.
        raw = counts("-ignore_editlist", "1", "-count_packets")
        return raw.get("nb_read_packets") == str(declared)
    except subprocess.TimeoutExpired:
        raise VideoError(503, "processing_timeout") from None
    except (subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError):
        return False


def _decode(path: Path, stage: Path, step: int, budget: Budget) -> tuple[int, tuple[Frame, ...]]:
    """Read frame timing incrementally. FFmpeg writes only selected JPEGs."""
    filters = (
        "settb=AVTB,showinfo@source=checksum=0,setpts=PTS-STARTPTS,"
        f"select='isnan(prev_selected_pts)+gt(floor(pts/{step}),floor(prev_selected_pts/{step}))',"
        "showinfo@sample=checksum=0,"
        "scale='min(320,iw)':'min(320,ih)':force_original_aspect_ratio=decrease"
    )
    command = [
        "ffmpeg",
        "-loglevel",
        "repeat+info",
        "-nostdin",
        "-nostats",
        "-hide_banner",
        "-xerror",
        "-n",
        "-threads",
        "2",
        "-max_pixels",
        str(budget.settings.max_video_pixels),
        "-filter_threads",
        "1",
        *_input_options(path),
        "-i",
        str(path),
        "-map",
        "0:V:0",
        "-vf",
        filters,
        "-fps_mode",
        "passthrough",
        "-frames:v",
        str(MAX_SAMPLES + 1),
        "-q:v",
        "3",
        "-start_number",
        "0",
        "frame_%06d.jpg",
    ]
    frames: list[Frame] = []
    count, previous = 0, -1
    first_pts = offset = 0
    budget.remaining()
    with subprocess.Popen(
        command,
        cwd=stage,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    ) as process:
        timer = None
        try:
            timer = Timer(budget.remaining(), process.kill)
            timer.start()
            assert process.stderr is not None
            for line in process.stderr:
                if b"File ended prematurely" in line:
                    raise ExtractionError("incomplete_decode")
                match = PTS.search(line)
                if not match:
                    continue
                budget.remaining()
                kind, raw = match.groups()
                if not (
                    raw.isdigit()
                    or (kind == b"source" and raw.startswith(b"-") and raw[1:].isdigit())
                ):
                    raise ExtractionError("invalid_timestamp")
                pts = int(raw)
                # FFmpeg offsets input timestamps by the container start. Keep sampling
                # relative to the first frame but retain a positive MP4 playback delay.
                if kind == b"source":
                    if count == 0:
                        first_pts = pts
                        if path.suffix == ".mp4":
                            offset = max(0, first_pts)
                    pts -= first_pts
                if pts + offset >= budget.settings.max_video_seconds * 1_000_000:
                    raise VideoError(422, "duration_limit")
                if kind == b"source":
                    if pts < previous:
                        raise ExtractionError("invalid_timestamp")
                    previous = pts
                    count += 1
                else:
                    require_space(budget.settings, stage)
                    if len(frames) >= MAX_SAMPLES:
                        raise ExtractionError("sample_limit")
                    timestamp = (pts + offset) / 1e6
                    if pts != previous or (frames and timestamp <= frames[-1].timestamp_seconds):
                        raise ExtractionError("invalid_timestamp")
                    frames.append(Frame(count - 1, timestamp, f"frame_{len(frames):06d}.jpg"))
            status = process.wait()
            budget.remaining()
            if status != 0:
                raise ExtractionError("decode_failed")
        finally:
            if timer is not None:
                timer.cancel()
            if process.poll() is None:
                process.kill()
    if not frames or not count:
        raise ExtractionError("no_readable_frames")
    return count, tuple(frames)


def extract_frames(
    settings: Settings,
    video_id: UUID,
    storage_path: str,
    interval_seconds: float,
    *,
    expected_bytes: int | None = None,
    budget: Budget | None = None,
) -> Extraction:
    """Publish a complete preview directory once. Never overwrite a previous run."""
    if not isinstance(video_id, UUID) or storage_path not in {
        f"videos/{video_id}/original.mp4",
        f"videos/{video_id}/original.webm",
    }:
        raise ExtractionError("unsafe_path")
    if (
        not math.isfinite(interval_seconds)
        or not MIN_INTERVAL_SECONDS <= interval_seconds <= MAX_INTERVAL_SECONDS
    ):
        raise ExtractionError("invalid_interval")
    budget = budget or Budget(settings)
    step = round(interval_seconds * 1_000_000)
    path = settings.storage_dir / storage_path
    root = settings.thumbnails_dir
    final = root / str(video_id)
    try:
        if path.resolve() != path or root.resolve() != root:
            raise ExtractionError("unsafe_path")
        if not path.is_file():
            raise ExtractionError("missing_original")
        if expected_bytes is not None and path.stat().st_size != expected_bytes:
            raise ExtractionError("original_size_mismatch")
        if final.exists() or final.is_symlink():
            raise ExtractionError("output_exists")
        duration, fps, width, height, expected = _probe(path, budget)
        check_media(settings, round(duration * 1000), width, height)
        budget.remaining()
        root.mkdir(parents=True, exist_ok=True)
        recover_decoded(root, video_id)
        require_space(settings, root)
        stage = Path(mkdtemp(prefix=f".{video_id}-", dir=root))
        try:
            count, frames = _decode(path, stage, step, budget)
            with decoded_stage(stage):
                if (
                    expected
                    and count != expected
                    and not _confirm_mp4_count(path, expected, count, budget)
                ):
                    raise ExtractionError("incomplete_decode")
                if sum(1 for _ in stage.glob("*.jpg")) != len(frames):
                    raise ExtractionError("incomplete_decode")
                for frame in frames:
                    budget.remaining()
                    encoded = np.fromfile(stage / frame.filename, dtype=np.uint8)
                    if not encoded.size or cv2.imdecode(encoded, cv2.IMREAD_COLOR) is None:
                        raise ExtractionError("invalid_thumbnail")
                result = Extraction(
                    str(video_id), duration, fps, count, width, height, step / 1e6, frames
                )
                (stage / "manifest.json").write_text(
                    json.dumps(asdict(result), indent=2, allow_nan=False), encoding="utf-8"
                )
                require_space(settings, stage)
                budget.remaining()
            stage.rename(final)
            return result
        finally:
            if stage.exists():
                shutil.rmtree(stage)
    except FileNotFoundError as exc:
        raise ExtractionError(
            "tool_unavailable" if exc.filename in ("ffmpeg", "ffprobe") else "missing_file"
        ) from None
    except (OSError, RuntimeError, cv2.error):
        raise ExtractionError("storage_or_media_error") from None
