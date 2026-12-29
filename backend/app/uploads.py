"""Bound multipart inputs and inspect local media before opening a DB transaction."""

import json
import shutil
import subprocess
import tempfile
from collections.abc import AsyncIterator
from fractions import Fraction
from pathlib import Path

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .limits import VideoError as VideoError
from .limits import require_space
from .models import Video


class SingleFileParser(MultiPartParser):
    """Reject extra parts and cap header buffering independently of the file limit."""

    started = False
    finished = False
    header_bytes = 0

    def on_part_begin(self) -> None:
        if self.started:
            raise MultiPartException("Extra part")
        self.started = True
        super().on_part_begin()

    def on_header_field(self, data: bytes, start: int, end: int) -> None:
        self.check_header(end - start + 1)
        super().on_header_field(data, start, end)

    def on_header_value(self, data: bytes, start: int, end: int) -> None:
        self.check_header(end - start)
        super().on_header_value(data, start, end)

    def check_header(self, size: int) -> None:
        self.header_bytes += size
        if self.header_bytes > 16_384:
            raise MultiPartException("Oversized headers")

    def on_end(self) -> None:
        self.finished = True
        super().on_end()


def check_origin(request: Request) -> None:
    settings = request.app.state.settings
    if request.headers.get("origin") not in (
        None,
        settings.frontend_origin,
        str(request.base_url).rstrip("/"),
    ):
        raise VideoError(403, "Request origin is not allowed.")


async def receive_file(request: Request) -> AsyncIterator[UploadFile]:
    """Cap even chunked requests before spooling, then check the exact file size."""
    settings = request.app.state.settings
    check_origin(request)
    if (
        request.headers.get("content-type", "").split(";")[0].strip().lower()
        != "multipart/form-data"
    ):
        raise VideoError(415, "Send multipart/form-data with one file field named file.")
    limit = settings.max_upload_mb * 1_000_000
    too_large = VideoError(413, f"Video exceeds the {settings.max_upload_mb} MB limit.")

    async def bounded_stream() -> AsyncIterator[bytes]:
        temp = Path(tempfile.gettempdir())
        remaining = limit + 16_384
        async for chunk in request.stream():
            remaining -= len(chunk)
            if remaining < 0:
                raise too_large
            await run_in_threadpool(require_space, settings, temp, len(chunk))
            yield chunk

    try:
        parser = SingleFileParser(request.headers, bounded_stream(), max_files=1, max_fields=0)
        form = await parser.parse()
    except OSError:
        raise VideoError(503, "storage_unavailable") from None
    except (MultiPartException, ValueError):
        raise VideoError(400, "Expected one multipart file field named file.") from None
    try:
        file = form.get("file")
        if not parser.finished or not isinstance(file, UploadFile) or not file.size:
            raise VideoError(400, "Provide a nonempty file in the file field.")
        if file.size > limit:
            raise too_large
        yield file
    finally:
        await form.close()


def prepare_video(file: UploadFile, interval: float) -> Video:
    name = (file.filename or "").strip()
    if not name.isprintable() or len(name) > 255 or any(c in name for c in "/\\:"):
        raise VideoError(400, "Use a plain filename of up to 255 characters.")
    stem, _, ext = name.rpartition(".")
    mime = {"mp4": "video/mp4", "webm": "video/webm"}.get(ext.lower())
    if not stem.strip() or not mime or (file.content_type or "").lower() != mime:
        raise VideoError(415, "Use .mp4 (video/mp4) or .webm (video/webm).")
    return Video.for_upload(
        ext.lower(),
        original_filename=name,
        mime_type=mime,
        file_size_bytes=file.size,
        sampling_interval_seconds=interval,
    )


def inspect_media(path: Path, video: Video) -> None:
    """Restrict FFprobe to local files and the expected demuxer."""
    mp4 = video.mime_type == "video/mp4"
    with path.open("rb") as source:
        header = source.read(64)
    if mp4:
        matches = header[4:8] == b"ftyp" and header[8:12] in {
            b"isom",
            b"iso2",
            b"iso4",
            b"iso5",
            b"iso6",
            b"mp41",
            b"mp42",
            b"avc1",
            b"M4V ",
            b"dash",
        }
    else:
        matches = header.startswith(bytes.fromhex("1a45dfa3")) and b"\x42\x82\x84webm" in header
    if not matches:
        raise VideoError(415, "File header does not match a supported MP4 or WebM container.")
    executable = shutil.which("ffprobe")
    if not executable:
        raise VideoError(503, "FFprobe is unavailable. Check the server PATH.")
    try:
        result = subprocess.run(
            [
                executable,
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                "mov" if mp4 else "matroska",
                "-select_streams",
                "V:0",
                "-show_entries",
                "stream=width,height,avg_frame_rate,codec_name:format=duration",
                "-of",
                "json",
                str(path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=20,
        )
        data = json.loads(result.stdout)
        stream = data["streams"][0]
        video.width, video.height = int(stream["width"]), int(stream["height"])
        video.duration_ms = round(float(data["format"]["duration"]) * 1000)
        if (
            not stream.get("codec_name")
            or min(video.width, video.height, video.duration_ms) <= 0
            or video.duration_ms >= 2**63
        ):
            raise ValueError
        rate = stream.get("avg_frame_rate", "0/0")
        video.fps = None if rate in ("0/0", "0/1", "N/A") else float(Fraction(rate))
        if video.fps is not None and video.fps <= 0:
            raise ValueError
    except subprocess.TimeoutExpired:
        raise VideoError(503, "probe_timeout") from None
    except (subprocess.CalledProcessError, KeyError, IndexError, ValueError, ArithmeticError):
        raise VideoError(422, "Cannot read video stream, dimensions or duration.") from None
