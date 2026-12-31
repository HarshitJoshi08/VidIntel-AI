"""Video-scoped Qdrant operations for one CLIP embedding space."""

import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from uuid import UUID, uuid5

import numpy as np
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import (
    ApiException,
    ResponseHandlingException,
    UnexpectedResponse,
)

from .config import Settings
from .extraction import Frame


class IndexFailure(RuntimeError):
    """Safe operational error, without request data or server response bodies."""


@contextmanager
def qdrant_operation(action: str) -> Iterator[None]:
    try:
        yield
    except UnexpectedResponse as exc:
        raise IndexFailure(
            f"Qdrant {action} failed (HTTP {exc.status_code}). Check collection and permissions."
        ) from None
    except (ResponseHandlingException, OSError):
        raise IndexFailure(
            f"Qdrant {action} failed. Check Docker, QDRANT_URL and connectivity."
        ) from None
    except ApiException:
        raise IndexFailure(f"Qdrant {action} failed. Check client/server compatibility.") from None


def _scope(video_id: UUID) -> models.Filter:
    if not isinstance(video_id, UUID):
        raise ValueError("A video UUID is required.")
    return models.Filter(
        must=[models.FieldCondition(key="video_id", match=models.MatchValue(value=str(video_id)))]
    )


def _vector(value: np.ndarray, size: int) -> list[float]:
    v = np.asarray(value)
    if v.shape != (size,) or v.dtype.kind != "f":
        raise ValueError(
            "Expected a single floating-point CLIP vector of the collection dimension."
        )
    v = v.astype(np.float32, copy=False)
    norm = np.linalg.norm(v)
    if not np.isfinite(norm) or norm == 0:
        raise ValueError("Expected a finite nonzero CLIP vector.")
    return (v / norm).tolist()


class FrameIndex:
    """Use a borrowed client. Derive the dense vector width from an encoder output."""

    def __init__(
        self,
        client: QdrantClient,
        settings: Settings,
        sample: np.ndarray,
        *,
        initialize: bool = False,
        for_search: bool = False,
    ) -> None:
        if for_search and initialize:
            raise ValueError("Search cannot initialize a collection.")
        self.client = client
        self.name = settings.qdrant_collection
        self.model = settings.clip_model
        self.size = len(sample)
        _vector(sample, self.size)
        with qdrant_operation("collection validation"):
            if not for_search and not client.collection_exists(self.name):
                if not initialize:
                    raise IndexFailure(
                        "Frame collection missing. Run python -m scripts.frames init."
                    )
                if not client.create_collection(
                    collection_name=self.name,
                    vectors_config=models.VectorParams(
                        size=self.size, distance=models.Distance.COSINE
                    ),
                ):
                    raise IndexFailure("Qdrant did not confirm collection creation.")
            # Successful searches need only the schema lookup. Confirm absence on 404.
            try:
                params = client.get_collection(self.name).config.params.vectors
            except UnexpectedResponse as exc:
                if (
                    for_search
                    and exc.status_code == 404
                    and not client.collection_exists(self.name)
                ):
                    raise IndexFailure(
                        "Frame collection missing. Run python -m scripts.frames init."
                    ) from None
                raise
        if (
            not isinstance(params, models.VectorParams)
            or params.size != self.size
            or params.distance != models.Distance.COSINE
            or params.multivector_config is not None
            or params.datatype not in (None, models.Datatype.FLOAT32)
        ):
            raise IndexFailure(
                f"Expected one unnamed float32 cosine vector of size {self.size}. "
                "Use a separate QDRANT_COLLECTION. Existing data was preserved."
            )

    def upsert(self, video_id: UUID, frames: Sequence[Frame], vectors: np.ndarray) -> list[str]:
        """Write one bounded batch and wait for the server to apply it."""
        _scope(video_id)
        if not 1 <= len(frames) <= 128 or vectors.shape != (len(frames), self.size):
            raise ValueError("Expected 1-128 frames with one vector per frame.")
        points = []
        ids: list[str] = []
        for frame, vector in zip(frames, vectors, strict=True):
            if (
                type(frame.source_index) is not int
                or frame.source_index < 0
                or not np.isfinite(frame.timestamp_seconds)
                or frame.timestamp_seconds < 0
                or not re.fullmatch(r"frame_[0-9]{6}[.]jpg", frame.filename)
            ):
                raise ValueError("Invalid frame metadata.")
            point_id = str(uuid5(video_id, f"source:{frame.source_index}"))
            if point_id in ids:
                raise ValueError("Duplicate source frame in batch.")
            ids.append(point_id)
            points.append(
                models.PointStruct(
                    id=point_id,
                    vector=_vector(vector, self.size),
                    payload={
                        "video_id": str(video_id),
                        "frame_number": frame.source_index,
                        "timestamp_seconds": float(frame.timestamp_seconds),
                        "frame_path": f"thumbnails/{video_id}/{frame.filename}",
                        "model": self.model,
                        "dimension": self.size,
                    },
                )
            )
        with qdrant_operation("batch upsert"):
            result = self.client.upsert(collection_name=self.name, points=points, wait=True)
            if result.status != models.UpdateStatus.COMPLETED:
                raise IndexFailure("Batch write unconfirmed. Retry the video.")
        return ids

    def search(
        self,
        query: np.ndarray,
        *,
        video_id: UUID | None = None,
        limit: int = 10,
        min_score: float | None = None,
    ) -> list[models.ScoredPoint]:
        """Return ranked payloads without returning stored vectors."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Search limit must be between 1 and 100.")
        # Qdrant can apply a strict float32 comparison. Include the boundary
        # in candidates and enforce the inclusive cutoff on returned scores.
        threshold = None
        if min_score is not None:
            if not 0 <= min_score <= 1:
                raise ValueError("Invalid minimum similarity.")
            threshold = float(np.nextafter(np.float32(min_score), np.float32(-1)))
        with qdrant_operation("search"):
            points = self.client.query_points(
                score_threshold=threshold,
                collection_name=self.name,
                query=_vector(query, self.size),
                query_filter=_scope(video_id) if video_id is not None else None,
                limit=limit,
                with_payload=True,
                with_vectors=False,
            ).points
        return points if min_score is None else [p for p in points if p.score >= min_score]

    def delete_video(self, video_id: UUID) -> None:
        """Delete only the requested video's points, including partial writes."""
        self._delete(_scope(video_id))

    def prune(self, video_id: UUID, keep: list[str]) -> None:
        """Remove stale samples after all batches of a complete manifest succeed."""
        if not keep:
            raise ValueError("Cannot prune with an empty manifest.")
        scope = _scope(video_id)
        scope.must_not = [models.HasIdCondition(has_id=keep)]
        self._delete(scope)

    def _delete(self, scope: models.Filter) -> None:
        with qdrant_operation("video cleanup"):
            result = self.client.delete(
                collection_name=self.name,
                points_selector=models.FilterSelector(filter=scope),
                wait=True,
            )
            if result.status != models.UpdateStatus.COMPLETED:
                raise IndexFailure("Video cleanup unconfirmed. Retry the operation.")
