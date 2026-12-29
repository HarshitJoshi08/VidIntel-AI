"""Read-only, offline-writer consistency report. Exit 0 clean, 1 review, 2 unavailable."""

import hashlib
import json
import sys
from contextlib import closing
from uuid import uuid5

from qdrant_client import models
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.config import load_settings
from backend.app.database import build_engine
from backend.app.indexing import PreviewFailure, load_manifest
from backend.app.models import Video
from backend.app.qdrant import build_qdrant_client


def points(client, name, uid):
    scope = models.Filter(
        must=[models.FieldCondition(key="video_id", match=models.MatchValue(value=uid))]
    )
    offset = None
    while True:
        rows, offset = client.scroll(
            collection_name=name,
            scroll_filter=scope,
            offset=offset,
            limit=128,
            with_payload=True,
            with_vectors=False,
        )
        yield from rows
        if offset is None:
            break


def inspect_video(settings, video, records):
    uid = str(video.id)
    issues = set()
    digest = None
    path = settings.videos_dir / uid / video.stored_filename
    try:
        if (
            video.stored_filename not in {"original.mp4", "original.webm"}
            or video.storage_path != video.relative_path
            or path.resolve(strict=True) != path
            or not path.is_file()
            or path.stat().st_nlink != 1
            or path.stat().st_size != video.file_size_bytes
        ):
            raise ValueError
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    except (OSError, RuntimeError, ValueError):
        issues.add("original_unavailable_or_inconsistent")

    folder = settings.thumbnails_dir / uid
    expected = {}
    if video.status == "completed":
        try:
            data = load_manifest(folder, video.id, expected=video)
            for f in data.frames:
                expected[str(uuid5(video.id, f"source:{f.source_index}"))] = f
            if len(expected) != video.processed_frame_count:
                issues.add("manifest_count")
        except (PreviewFailure, OSError, RuntimeError, ValueError):
            issues.add("invalid_or_missing_previews")
    else:
        if video.status != "queued":
            issues.add("review_processing_state")
        if folder.exists() or folder.is_symlink():
            issues.add("unpublished_previews")
    count = 0
    for record in records:
        count += 1
        frame = expected.pop(str(record.id), None)
        payload = record.payload or {}
        if not frame or any(
            payload.get(k) != v
            for k, v in {
                "video_id": uid,
                "frame_number": frame.source_index,
                "timestamp_seconds": frame.timestamp_seconds,
                "frame_path": f"thumbnails/{uid}/{frame.filename}",
                "dimension": 512,
                "model": settings.clip_model,
            }.items()
        ):
            issues.add("unexpected_point_or_payload")
    if expected or count != video.processed_frame_count:
        issues.add("point_mismatch")
    return dict(
        id=uid,
        status=video.status,
        sha256=digest,
        frames=video.processed_frame_count,
        points=count,
        issues=sorted(issues),
    )


def report(settings, videos, client):
    name = settings.qdrant_collection
    present = client.collection_exists(name)
    issues = []
    total = 0
    if present:
        params = client.get_collection(name).config.params.vectors
        if (
            not isinstance(params, models.VectorParams)
            or params.size != 512
            or params.distance != models.Distance.COSINE
            or params.multivector_config is not None
            or params.datatype not in (None, models.Datatype.FLOAT32)
        ):
            issues.append("unexpected_collection_schema")
        total = client.count(collection_name=name, exact=True).count
    rows = [
        inspect_video(settings, v, points(client, name, str(v.id)) if present else ())
        for v in videos
    ]
    ids = {r["id"] for r in rows}
    if not present and any(r["status"] == "completed" for r in rows):
        issues.append("collection_missing")
    if sum(r["points"] for r in rows) != total:
        issues.append("unmatched_points_or_concurrent_changes")
    for label, root in (("videos", settings.videos_dir), ("thumbnails", settings.thumbnails_dir)):
        if root.resolve() != root or root.is_symlink():
            issues.append(label + "_unsafe_root")
        elif root.exists() and any(entry.name not in ids for entry in root.iterdir()):
            issues.append(label + "_unregistered_entries")
    return dict(
        ok=not issues and not any(r["issues"] for r in rows),
        issues=issues,
        video_count=len(rows),
        point_count=total,
        collection_present=present,
        videos=rows,
    )


def main():
    try:
        settings = load_settings()
        engine = build_engine(settings)
        try:
            with closing(build_qdrant_client(settings)) as client, Session(engine) as db:
                db.execute(text("SET TRANSACTION READ ONLY"))
                result = report(settings, db.scalars(select(Video).order_by(Video.id)), client)
        finally:
            engine.dispose()
    except Exception:
        print('{"ok":false,"error":"incomplete_check_verify_settings_services_and_storage"}')
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
