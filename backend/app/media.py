"""Serve immutable originals using only server-generated storage names."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.responses import FileResponse

from .database import get_session
from .models import Video
from .uploads import VideoError, check_origin

router = APIRouter(prefix="/videos", tags=["videos"])
TYPES = {"original.mp4": "video/mp4", "original.webm": "video/webm"}
CONTENT = {mime: {"schema": {"type": "string", "format": "binary"}} for mime in TYPES.values()}


def playback_url(video_id: UUID, seconds: float) -> str:
    """Use decimal seconds even for sub-millisecond offsets. UUIDs are URL-safe."""
    offset = f"{seconds:.6f}".rstrip("0").rstrip(".")
    return f"/api/videos/{video_id}/stream#t={offset}"


@router.head("/{video_id}/stream", response_class=FileResponse)
@router.get(
    "/{video_id}/stream",
    response_class=FileResponse,
    responses={
        200: {"content": CONTENT},
        206: {"description": "Partial content", "content": CONTENT},
        404: {"description": "Original unavailable"},
        416: {"description": "Range outside the file"},
    },
)
def stream_video(
    video_id: UUID,
    request: Request,
    db: Annotated[Session, Depends(get_session, scope="function")],
) -> FileResponse:
    """Release the database session before Starlette streams the file or byte ranges."""
    check_origin(request)
    try:
        video = db.get(Video, video_id)
    except SQLAlchemyError:
        raise VideoError(503, "Video metadata unavailable.") from None
    missing = VideoError(404, "Original unavailable.")
    if video is None or video.id != video_id:
        raise missing
    name = video.stored_filename
    mime = TYPES.get(name)
    if not mime or video.mime_type != mime or video.storage_path != f"videos/{video_id}/{name}":
        raise missing

    path = request.app.state.settings.videos_dir / str(video_id) / name
    try:
        if path.resolve(strict=True) != path or not path.is_file():
            raise missing
        info = path.stat()
        if info.st_nlink != 1 or info.st_size != video.file_size_bytes:
            raise missing
    except (OSError, RuntimeError):
        raise missing from None

    return FileResponse(
        path,
        stat_result=info,
        media_type=mime,
        headers={
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
