"""Rank CLIP matches and expose only previews belonging to completed videos."""

import math
import re
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Path, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from qdrant_client import models
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .admission import single_request
from .config import Settings
from .database import get_session
from .media import playback_url
from .media_files import JPEG_LIMIT, read_media
from .models import Video
from .uploads import VideoError

router = APIRouter(tags=["search"])
Database = Annotated[Session, Depends(get_session)]


class SearchRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"query": "a bicycle on a street", "limit": 5}]},
    )
    query: str = Field(min_length=1, max_length=512)
    limit: int = Field(default=10, strict=True, ge=1, le=50)
    video_id: UUID | None = None
    sensitivity: Literal["broad", "balanced", "strict"] = "balanced"

    def threshold(self, baseline: float) -> float:
        delta = {"broad": -0.03, "balanced": 0.0, "strict": 0.03}[self.sensitivity]
        return min(1.0, max(0.0, round(baseline + delta, 8)))

    @field_validator("query")
    @classmethod
    def normalize(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value or not value.isprintable():
            raise ValueError("Use a nonblank query.")
        return value


class Match(BaseModel):
    point_id: UUID
    video_id: UUID
    frame_number: int
    timestamp_seconds: float
    thumbnail_url: str
    playback_url: str
    score: float = Field(description="Cosine similarity. Higher scores rank first.")
    original_filename: str
    duration_ms: int
    width: int
    height: int


class Payload(BaseModel):
    """Validate untrusted point fields before using them for lookups."""

    model_config = ConfigDict(strict=True, allow_inf_nan=False)
    video_id: str
    frame_number: int = Field(ge=0)
    timestamp_seconds: float = Field(ge=0)
    frame_path: str
    model: str
    dimension: int


def _candidates(
    request: Request, body: SearchRequest, threshold: float
) -> tuple[int, list[models.ScoredPoint]]:
    from .embeddings import EmbeddingError, get_clip_service
    from .frame_index import FrameIndex, IndexFailure

    state = request.app.state
    try:
        vector = get_clip_service(state.settings).embed_texts([body.query])[0]
    except ValueError:
        raise VideoError(422, "Use a shorter query within the CLIP token limit.") from None
    except EmbeddingError:
        raise VideoError(503, "Text embedding unavailable.") from None
    try:
        index = FrameIndex(state.qdrant, state.settings, vector, for_search=True)
        return len(vector), index.search(
            vector, video_id=body.video_id, min_score=threshold, limit=min(100, body.limit * 4)
        )
    except IndexFailure:
        raise VideoError(
            503, "Frame index unavailable. Check Qdrant and collection setup."
        ) from None


def _completed(db: Session, ids: set[UUID]) -> dict[UUID, Video]:
    if not ids:
        return {}
    try:
        query = select(Video).where(Video.id.in_(ids), Video.status == "completed")
        return {row.id: row for row in db.scalars(query)}
    except SQLAlchemyError:
        raise VideoError(503, "Video metadata unavailable.") from None


def _previews(
    settings: Settings, video: Video, samples: set[int], *, include_image: bool = False
) -> dict[int, tuple[int, float, bytes]]:
    """Only open canonical generated names beneath the configured thumbnail root."""
    from .indexing import PreviewFailure, load_manifest

    folder = settings.thumbnails_dir / str(video.id)
    try:
        data = load_manifest(folder, video.id, expected=video, check_files=False)
    except (PreviewFailure, OSError, RuntimeError, ValueError, OverflowError):
        return {}
    if len(data.frames) != video.processed_frame_count:
        return {}
    found = {}
    for sample in samples:
        if not 0 <= sample < len(data.frames):
            continue
        frame = data.frames[sample]
        path = folder / frame.filename
        try:
            image = read_media(path, JPEG_LIMIT)
            if image.startswith(b"\xff\xd8\xff") and image.endswith(b"\xff\xd9"):
                found[sample] = (
                    frame.source_index,
                    frame.timestamp_seconds,
                    image if include_image else b"",
                )
        except (OSError, RuntimeError):
            continue
    return found


def _rank_matches(matches: list[Match], limit: int, window: float) -> list[Match]:
    """Keep the strongest validated matches, comparing only against retained timestamps."""
    if not window:
        return sorted(matches, key=lambda item: -item.score)[:limit]

    # Resolve equal scores within each video by earliest timestamp, independent of hit order.
    ordered = sorted(matches, key=lambda m: (-m.score, m.video_id, m.timestamp_seconds, m.point_id))
    radius = Decimal(str(window))
    times: dict[UUID, list[Decimal]] = {}
    kept = []
    for match in ordered:
        previous = times.setdefault(match.video_id, [])
        # Decimal seconds keep fractional boundaries such as 2.1 - 1.1 inclusive.
        timestamp = Decimal(str(match.timestamp_seconds))
        if any(abs(timestamp - other) <= radius for other in previous):
            continue
        previous.append(timestamp)
        kept.append(match)
        if len(kept) == limit:
            break
    return kept


@router.post(
    "/search",
    dependencies=[Depends(single_request("search"))],
    responses={
        429: {"description": "Search busy"},
        200: {
            "content": {
                "application/json": {
                    "example": [
                        {
                            "point_id": "f1fd77d7-9afd-512d-9987-83773a2f5998",
                            "video_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                            "frame_number": 48,
                            "timestamp_seconds": 2.0,
                            "thumbnail_url": "/api/videos/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/thumbnails/1",
                            "playback_url": "/api/videos/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/stream#t=2",
                            "score": 0.31,
                            "original_filename": "street.mp4",
                            "duration_ms": 5000,
                            "width": 640,
                            "height": 360,
                        }
                    ]
                }
            }
        },
        503: {"description": "Search service unavailable"},
    },
)
def search(body: SearchRequest, request: Request, db: Database) -> list[Match]:
    """Return ranked frame matches from completed videos. Stale points are skipped."""
    settings = request.app.state.settings
    grouped: dict[UUID, list[tuple[int, Payload, float, UUID]]] = {}
    threshold = body.threshold(settings.search_min_score)
    dimension, hits = _candidates(request, body, threshold)
    for hit in hits:
        try:
            payload = Payload.model_validate(hit.payload)
            uid = UUID(payload.video_id)
        except (ValidationError, ValueError):
            continue
        if body.video_id is not None and uid != body.video_id:
            continue
        name = re.fullmatch(rf"thumbnails/{uid}/frame_([0-9]{{6}})\.jpg", payload.frame_path)
        point = uuid5(uid, f"source:{payload.frame_number}")
        if (
            not name
            or str(uid) != payload.video_id
            or str(hit.id) != str(point)
            or payload.model != settings.clip_model
            or payload.dimension != dimension
            or not math.isfinite(hit.score)
            or hit.score < threshold
        ):
            continue
        grouped.setdefault(uid, []).append((int(name[1]), payload, hit.score, point))

    matches = []
    for uid, video in _completed(db, set(grouped)).items():
        entries = grouped[uid]
        previews = _previews(settings, video, {item[0] for item in entries})
        for sample, payload, score, point in entries:
            if sample not in previews or previews[sample][:2] != (
                payload.frame_number,
                payload.timestamp_seconds,
            ):
                continue
            matches.append(
                Match(
                    point_id=point,
                    video_id=uid,
                    score=score,
                    timestamp_seconds=payload.timestamp_seconds,
                    frame_number=payload.frame_number,
                    thumbnail_url=f"/api/videos/{uid}/thumbnails/{sample}",
                    playback_url=playback_url(uid, payload.timestamp_seconds),
                    original_filename=video.original_filename,
                    duration_ms=video.duration_ms,
                    width=video.width,
                    height=video.height,
                )
            )
    return _rank_matches(matches, body.limit, settings.search_duplicate_window_seconds)


@router.get(
    "/videos/{video_id}/thumbnails/{sample}",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
def thumbnail(
    video_id: UUID, sample: Annotated[int, Path(ge=0, le=9999)], request: Request, db: Database
) -> Response:
    """Serve one manifest-listed JPEG by zero-based sample ordinal."""
    video = _completed(db, {video_id}).get(video_id)
    if video is not None:
        preview = _previews(request.app.state.settings, video, {sample}, include_image=True).get(
            sample
        )
        if preview:
            return Response(
                preview[2],
                media_type="image/jpeg",
                headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
            )
    raise VideoError(404, "Thumbnail unavailable.")
