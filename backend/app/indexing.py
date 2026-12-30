"""Stream a trusted local Phase 7 manifest into the frame index."""

from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from typing import Protocol
from uuid import UUID

import numpy as np
from PIL import Image
from pydantic import TypeAdapter, ValidationError

from .config import Settings
from .extraction import MAX_SAMPLES, Extraction
from .frame_index import FrameIndex, IndexFailure
from .limits import Budget
from .media_files import JPEG_LIMIT, MANIFEST_LIMIT, media_stat, read_media
from .models import Video


class PreviewFailure(IndexFailure):
    """The published manifest or preview files cannot be used."""


class ImageEncoder(Protocol):
    def embed_images(self, images: list[Image.Image]) -> np.ndarray: ...


def load_manifest(
    folder: Path, video_id: UUID, *, expected: Video | None = None, check_files: bool = True
) -> Extraction:
    """Search checks individual files on demand. Indexing checks all before writing."""
    try:
        raw = read_media(folder / "manifest.json", MANIFEST_LIMIT)
        data = TypeAdapter(Extraction).validate_json(raw, strict=True)
    except OSError:
        raise PreviewFailure("Missing or unsafe manifest.") from None
    except ValidationError:
        raise PreviewFailure("Invalid Phase 7 manifest structure.") from None
    if data.video_id != str(video_id) or not 1 <= len(data.frames) <= MAX_SAMPLES:
        raise PreviewFailure("Manifest video ID or sample count mismatch.")
    previous_index, previous_time = -1, -1.0
    for i, frame in enumerate(data.frames):
        if (
            frame.filename != f"frame_{i:06d}.jpg"
            or not previous_index < frame.source_index < data.frame_count
            or not np.isfinite(frame.timestamp_seconds)
            or not previous_time < frame.timestamp_seconds
            or frame.timestamp_seconds < 0
        ):
            raise PreviewFailure("Invalid frame reference or order in manifest.")
        if check_files:
            try:
                if media_stat(folder / frame.filename).st_size > JPEG_LIMIT:
                    raise PreviewFailure("Oversized preview.")
            except OSError:
                raise PreviewFailure("Missing or unsafe preview.") from None
        previous_index, previous_time = frame.source_index, frame.timestamp_seconds
    if expected is not None and (
        expected.id != video_id
        or data.interval_seconds != round(expected.sampling_interval_seconds * 1e6) / 1e6
        or (data.width, data.height) != (expected.width, expected.height)
        or not np.isfinite(data.duration_seconds)
        or round(data.duration_seconds * 1000) != expected.duration_ms
    ):
        raise PreviewFailure("Manifest does not match the registered upload.")
    return data


def index_video(
    index: FrameIndex,
    settings: Settings,
    video_id: UUID,
    encoder: ImageEncoder,
    *,
    expected: Video | None = None,
    budget: Budget | None = None,
) -> int:
    """Upsert first. An interrupted run can be replayed without changing IDs."""
    if not isinstance(video_id, UUID):
        raise ValueError("A video UUID is required.")
    folder = settings.thumbnails_dir / str(video_id)
    budget = budget or Budget(settings)
    budget.remaining()
    ids: list[str] = []
    try:
        data = load_manifest(folder, video_id, expected=expected)
        frames = data.frames
        step = settings.clip_batch_size
        for start in range(0, len(frames), step):
            budget.remaining()
            batch = frames[start : start + step]
            with ExitStack() as stack:
                images = []
                for frame in batch:
                    image = stack.enter_context(
                        Image.open(
                            BytesIO(read_media(folder / frame.filename, JPEG_LIMIT)),
                            formats=["JPEG"],
                        )
                    )
                    if max(image.size) > 320:
                        raise PreviewFailure("Unexpected thumbnail dimensions.")
                    images.append(image)
                budget.remaining()
                vectors = encoder.embed_images(images)
            budget.remaining()
            ids.extend(index.upsert(video_id, batch, vectors))
    except (OSError, Image.DecompressionBombError):
        raise PreviewFailure(
            "Cannot read extracted frames. Check the manifest and JPEG files."
        ) from None
    budget.remaining()
    index.prune(video_id, ids)
    budget.remaining()
    return len(ids)
