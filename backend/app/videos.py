"""Upload and browse video metadata without exposing host storage paths."""

import shutil
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from .admission import single_request
from .database import get_session
from .limits import check_media, require_space
from .models import Video
from .processing import process_video
from .uploads import VideoError, inspect_media, prepare_video, receive_file

router = APIRouter(prefix="/videos", tags=["videos"])
Database = Annotated[Session, Depends(get_session)]


class VideoInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    original_filename: str
    mime_type: str
    file_size_bytes: int
    duration_ms: int
    width: int
    height: int
    fps: float | None
    uploaded_at: datetime
    status: str
    processed_frame_count: int
    sampling_interval_seconds: float
    error_code: str | None
    created_at: datetime
    updated_at: datetime


# The bounded streaming dependency handles parsing instead of FastAPI's eager form parser.
UPLOAD_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {"file": {"type": "string", "format": "binary"}},
                }
            }
        },
    }
}


def _upload_outcome(engine: Engine, xid: str, video_id: UUID) -> str:
    """Only a definitive abort with no row permits removal after a commit error."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SET LOCAL statement_timeout = '3s'"))
            outcome = conn.scalar(text("SELECT pg_xact_status(CAST(:xid AS xid8))"), {"xid": xid})
            saved = conn.scalar(select(Video.id).where(Video.id == video_id))
            if outcome == "committed" and saved == video_id:
                return "committed"
            if outcome == "aborted" and saved is None:
                return "aborted"
    except (SQLAlchemyError, OSError):
        pass
    return "unknown"


@router.post(
    "",
    status_code=201,
    openapi_extra=UPLOAD_BODY,
    dependencies=[Depends(single_request("upload"))],
    responses={429: {"description": "Upload busy"}},
)
def upload_video(
    request: Request, file: Annotated[UploadFile, Depends(receive_file)], session: Database
) -> VideoInfo:
    settings = request.app.state.settings
    video = prepare_video(file, settings.frame_interval_seconds)
    path = settings.storage_dir / video.relative_path
    try:
        settings.videos_dir.mkdir(parents=True, exist_ok=True)
        if settings.videos_dir.resolve() != settings.videos_dir:
            raise VideoError(503, "Unsafe video storage directory.")
        require_space(settings, settings.videos_dir, video.file_size_bytes)
        path.parent.mkdir()
        commit_started = False
        try:
            with path.open("xb") as output:
                shutil.copyfileobj(file.file, output, length=1024 * 1024)
            inspect_media(path, video)
            check_media(settings, video.duration_ms, video.width, video.height)
            video.sampling_interval_seconds = settings.upload_interval(video.duration_ms)
            with session.begin():
                session.add(video)
                session.flush()
                response = VideoInfo.model_validate(video)
                xid = session.execute(text("SELECT pg_current_xact_id()::text")).scalar_one()
                commit_started = True
        except Exception:
            if commit_started:
                # Commit can succeed even if its acknowledgement never reaches the driver.
                outcome = _upload_outcome(request.app.state.engine, xid, response.id)
                if outcome == "committed":
                    return response
                if outcome != "aborted":
                    raise VideoError(
                        503, "Upload outcome uncertain. Check the library before retrying."
                    ) from None
            path.unlink(missing_ok=True)
            path.parent.rmdir()
            raise
    except OSError:
        raise VideoError(503, "Cannot store video. Check disk space and permissions.") from None
    except SQLAlchemyError:
        raise VideoError(503, "Could not save video metadata.") from None
    return response


@router.get("")
def list_videos(
    session: Database,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2147483647)] = 0,
) -> list[VideoInfo]:
    query = (
        select(Video)
        .order_by(Video.uploaded_at.desc(), Video.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [VideoInfo.model_validate(row) for row in session.scalars(query)]


@router.get("/{video_id}")
def get_video(video_id: UUID, session: Database) -> VideoInfo:
    video = session.get(Video, video_id)
    if video is None:
        raise VideoError(404, "Video not found.")
    return VideoInfo.model_validate(video)


@router.post(
    "/{video_id}/process",
    dependencies=[Depends(single_request("process"))],
    responses={409: {"description": "Processor busy"}},
)
def process(video_id: UUID, request: Request) -> VideoInfo:
    """Wait for extraction and indexing. Retry interrupted or failed attempts."""
    state = request.app.state
    return VideoInfo.model_validate(
        process_video(video_id, state.engine, state.settings, state.qdrant, state.logger)
    )
