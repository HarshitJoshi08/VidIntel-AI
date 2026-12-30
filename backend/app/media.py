"""Serve immutable originals using only server-generated storage names."""

from contextlib import AsyncExitStack, asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.responses import FileResponse, JSONResponse
from starlette.types import Receive, Scope, Send

from .database import get_session
from .media_files import UnavailableFile, check_handle, media_stat
from .models import Video
from .uploads import VideoError

router = APIRouter(prefix="/videos", tags=["videos"])
TYPES = {"original.mp4": "video/mp4", "original.webm": "video/webm"}
CONTENT = {mime: {"schema": {"type": "string", "format": "binary"}} for mime in TYPES.values()}


class OriginalResponse(FileResponse):
    """Keep Starlette range parsing and stream only from a verified handle."""

    @asynccontextmanager
    async def _open_file(self):
        # Starlette 1.11.2 opens the file before sending response headers.
        async with AsyncExitStack() as stack:
            try:
                stream, opened = await stack.enter_async_context(super()._open_file())
                check_handle(self.stat_result, opened)
            except (OSError, RuntimeError):
                raise UnavailableFile from None
            self._verified = True
            yield stream, opened

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Path-based offload would reopen the name without checking the handle.
        extensions = dict(scope.get("extensions", {}))
        extensions.pop("http.response.pathsend", None)
        self._verified = False

        async def checked_send(message):
            # Fail closed if a future Starlette version skips the open hook.
            if (
                message["type"] == "http.response.start"
                and scope["method"] != "HEAD"
                and not self._verified
            ):
                raise UnavailableFile
            await send(message)

        try:
            await super().__call__({**scope, "extensions": extensions}, receive, checked_send)
        except UnavailableFile:
            await JSONResponse({"detail": "Original unavailable."}, 404)(scope, receive, send)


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
        info = media_stat(path)
    except UnavailableFile:
        raise missing from None
    if info.st_size != video.file_size_bytes:
        raise missing

    return OriginalResponse(
        path,
        stat_result=info,
        media_type=mime,
        headers={
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
