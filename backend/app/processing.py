"""One synchronous processing slot per PostgreSQL database."""

import logging
from uuid import UUID

from qdrant_client import QdrantClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .config import Settings
from .limits import Budget, check_media
from .models import Video
from .observability import emit
from .uploads import VideoError


def _index(video: Video, settings: Settings, client: QdrantClient) -> int:
    budget = Budget(settings)
    # Keep the ML stack out of API startup and ordinary upload requests.
    from .embeddings import EmbeddingError, get_clip_service
    from .extraction import ExtractionError, extract_frames
    from .frame_index import FrameIndex, IndexFailure
    from .indexing import PreviewFailure, index_video

    try:
        budget.remaining()
        check_media(settings, video.duration_ms, video.width, video.height)
        extract_frames(
            settings,
            video.id,
            video.storage_path,
            video.sampling_interval_seconds,
            expected_bytes=video.file_size_bytes,
            budget=budget,
        )
    except ExtractionError as exc:
        # Only reuse a published directory. index_video validates it before upsert.
        if str(exc) != "output_exists":
            raise VideoError(422, str(exc)) from None

    try:
        budget.remaining()
        encoder = get_clip_service(settings)
        budget.remaining()
        sample = encoder.embed_texts(["a video frame"])[0]
        budget.remaining()
        index = FrameIndex(client, settings, sample, initialize=True)
        return index_video(index, settings, video.id, encoder, expected=video, budget=budget)
    except EmbeddingError:
        raise VideoError(503, "clip_failed") from None
    except PreviewFailure:
        raise VideoError(422, "invalid_previews") from None
    except IndexFailure:
        raise VideoError(503, "frame_index_failed") from None


def process_video(
    video_id: UUID,
    engine: Engine,
    settings: Settings,
    client: QdrantClient,
    logger: logging.Logger,
) -> Video:
    """Commit the claim before inference. A new lock holder can reclaim a crashed run."""
    try:
        with engine.connect() as conn:
            # A detached session closes physically on exit, releasing its advisory
            # lock even on exceptions. Never return a locked session to the pool.
            conn.detach()
            with conn.begin():
                if not conn.scalar(text("SELECT pg_try_advisory_lock(1447642185, 10)")):
                    raise VideoError(409, "Video processor busy. Retry later.")
            with Session(conn, expire_on_commit=False) as db:
                with db.begin():
                    video = db.get(Video, video_id, with_for_update=True)
                    if video is None:
                        raise VideoError(404, "Video not found.")
                    if video.status == "completed":
                        return video
                    if video.status not in {"queued", "processing", "failed"}:
                        raise VideoError(409, "Video cannot be processed.")
                    video.status = "processing"
                    video.processed_frame_count = 0
                    video.error_code = None
                    # Reload generated storage_path inside the claim transaction.
                    db.flush()
                    db.refresh(video)

                emit(logger, "processing.started", video_id=str(video_id))
                try:
                    count = _index(video, settings, client)
                except Exception as exc:
                    failure = (
                        exc if isinstance(exc, VideoError) else VideoError(500, "processing_failed")
                    )
                    with db.begin():
                        video.status = "failed"
                        video.error_code = failure.detail
                    emit(
                        logger,
                        "processing.failed",
                        logging.ERROR,
                        video_id=str(video_id),
                        error_code=failure.detail,
                    )
                    raise failure from None

                with db.begin():
                    video.processed_frame_count = count
                    video.status = "completed"
                    db.flush()
                    db.refresh(video)
                emit(logger, "processing.completed", video_id=str(video_id), frames=count)
                return video
    except SQLAlchemyError:
        raise VideoError(503, "Check PostgreSQL and video status before retrying.") from None
