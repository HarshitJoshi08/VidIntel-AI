"""Extract previews for one registered video without updating its database row."""

import argparse
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.config import load_settings
from backend.app.database import build_engine
from backend.app.extraction import ExtractionError, extract_frames
from backend.app.limits import VideoError
from backend.app.models import Video


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video_id", type=UUID)
    args = parser.parse_args()
    settings = load_settings()
    engine = build_engine(settings)
    try:
        with Session(engine) as session:
            row = session.execute(
                select(Video.storage_path, Video.sampling_interval_seconds).where(
                    Video.id == args.video_id
                )
            ).one_or_none()
    except SQLAlchemyError:
        parser.error("Cannot read video metadata. Check PostgreSQL and migrations.")
    finally:
        engine.dispose()
    if row is None:
        parser.error("Video not found.")
    try:
        result = extract_frames(settings, args.video_id, *row)
    except (ExtractionError, VideoError) as exc:
        parser.error(str(exc))
    print(
        f"{result.frame_count} decoded, {len(result.frames)} previews. "
        f"See thumbnails/{result.video_id}/manifest.json under STORAGE_DIR."
    )


if __name__ == "__main__":
    main()
