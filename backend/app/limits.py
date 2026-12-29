"""Resource checks shared by upload, extraction and synchronous indexing."""

import shutil
from pathlib import Path
from time import monotonic

from .config import Settings


class VideoError(Exception):
    """Only pass public, application-controlled messages."""

    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail
        super().__init__(detail)


def require_space(settings: Settings, directory: Path, incoming: int = 0) -> None:
    try:
        free = shutil.disk_usage(directory).free
    except OSError:
        raise VideoError(503, "storage_unavailable") from None
    if free < settings.min_free_disk_mb * 1_000_000 + incoming:
        raise VideoError(507, "insufficient_disk_space")


def check_media(settings: Settings, duration_ms: int, width: int, height: int) -> None:
    if duration_ms > settings.max_video_seconds * 1000:
        raise VideoError(422, "duration_limit")
    if width * height > settings.max_video_pixels:
        raise VideoError(422, "resolution_limit")


class Budget:
    """One monotonic deadline. Non-interruptible operations finish before checking again."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.end = monotonic() + settings.processing_timeout_seconds

    def remaining(self) -> float:
        left = self.end - monotonic()
        if left <= 0:
            raise VideoError(503, "processing_timeout")
        return left
