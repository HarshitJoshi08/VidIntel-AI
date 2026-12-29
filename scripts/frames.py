"""Explicit CLIP and Qdrant operations. Never change PostgreSQL or local media."""

import argparse
import json
from contextlib import closing
from uuid import UUID, uuid4

import numpy as np
from qdrant_client import QdrantClient, models

from backend.app.config import Settings, load_settings
from backend.app.extraction import Frame
from backend.app.frame_index import FrameIndex, IndexFailure, qdrant_operation
from backend.app.indexing import index_video
from backend.app.limits import VideoError
from backend.app.qdrant import build_qdrant_client


def smoke(client: QdrantClient, settings: Settings, sample: np.ndarray) -> None:
    """Exercise real cosine ordering and video isolation with a temporary collection."""
    name = f"vidintel_smoke_{uuid4().hex}"
    temp = settings.model_copy(update={"qdrant_collection": name})
    with qdrant_operation("smoke test"):
        created = client.create_collection(
            collection_name=name,
            vectors_config=models.VectorParams(size=len(sample), distance=models.Distance.COSINE),
        )
        if not created:
            raise IndexFailure("Temporary collection creation unconfirmed.")
        try:
            index = FrameIndex(client, temp, sample)
            first, second = uuid4(), uuid4()
            frames = [Frame(0, 0.0, "frame_000000.jpg"), Frame(48, 2.0, "frame_000001.jpg")]
            other = np.roll(sample, 1)
            if abs(float(other @ sample)) > 0.99:
                other = np.eye(1, len(sample), dtype=np.float32)[0]
            batch = np.stack([sample, other])
            ids = index.upsert(first, frames, batch)
            index.upsert(second, frames[:1], np.stack([-sample]))
            retry = index.upsert(first, frames, batch)
            hits = index.search(sample)
            if ids != retry or client.count(name, exact=True).count != 3 or len(hits) != 3:
                raise IndexFailure("Retry or point count check failed.")
            if (
                hits[0].id != ids[0]
                or hits[0].score < 0.999
                or hits[0].payload["video_id"] != str(first)
            ):
                raise IndexFailure("Cosine ordering or payload check failed.")
            scoped = index.search(sample, video_id=second)
            if len(scoped) != 1 or scoped[0].payload["video_id"] != str(second):
                raise IndexFailure("Video filter check failed.")
            print(json.dumps(hits[0].payload))
            index.prune(first, ids[:1])
            if len(index.search(sample, video_id=first)) != 1:
                raise IndexFailure("Stale frame cleanup failed.")
            index.delete_video(first)
            index.delete_video(first)
            remaining = index.search(sample)
            if len(remaining) != 1 or remaining[0].payload["video_id"] != str(second):
                raise IndexFailure("Video deletion isolation failed.")
            index.delete_video(second)
            if client.count(name, exact=True).count:
                raise IndexFailure("Final deletion failed.")
        finally:
            if not client.delete_collection(name):
                raise IndexFailure("Could not clean up the temporary collection.")
    print(
        "PASS: batch, retry, ranking, payload, filter, prune and delete. Temporary collection removed."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("init")
    commands.add_parser("smoke")
    commands.add_parser("index").add_argument("video_id", type=UUID)
    search = commands.add_parser("search")
    search.add_argument("--video-id", type=UUID)
    search.add_argument("--limit", type=int, default=10)
    delete = commands.add_parser("delete")
    delete.add_argument("video_id", type=UUID)
    delete.add_argument("--confirm", action="store_true", required=True)
    args = parser.parse_args()
    from backend.app.embeddings import EmbeddingError, get_clip_service

    try:
        try:
            settings = load_settings()
        except RuntimeError:
            parser.error("Invalid settings. Check .env against .env.example.")
        with closing(build_qdrant_client(settings)) as client:
            with qdrant_operation("connection"):
                client.get_collections()
            encoder = get_clip_service(settings)
            prompt = input("Search text: ") if args.action == "search" else "a video frame"
            sample = encoder.embed_texts([prompt])[0]
            if args.action == "smoke":
                smoke(client, settings, sample)
                return
            index = FrameIndex(client, settings, sample, initialize=args.action == "init")
            if args.action == "init":
                print(f"Ready: {index.name}, {index.size} dimensions, cosine")
            elif args.action == "index":
                count = index_video(index, settings, args.video_id, encoder)
                print(f"Indexed {count} frames for {args.video_id}")
            elif args.action == "delete":
                index.delete_video(args.video_id)
                print(f"Deleted vectors for {args.video_id}")
            else:
                hits = index.search(sample, video_id=args.video_id, limit=args.limit)
                print(
                    json.dumps(
                        [dict(id=h.id, score=h.score, payload=h.payload) for h in hits], indent=2
                    )
                )
    except (IndexFailure, EmbeddingError, VideoError) as exc:
        parser.error(str(exc))
    except (ValueError, EOFError):
        parser.error("Check settings, nonblank CLIP text, vector dimensions and limit (1-100).")


if __name__ == "__main__":
    main()
