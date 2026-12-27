"""PostgreSQL metadata for validated uploads. Vector data belongs in Qdrant."""

import re
from datetime import datetime
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Alembic's source of application metadata."""


class Video(Base):
    """One uploaded file. Only storage_path is used to locate it under STORAGE_DIR."""

    __tablename__ = "videos"
    __table_args__ = (
        sa.CheckConstraint("original_filename ~ '[^[:space:]]'", name="ck_video_name"),
        sa.CheckConstraint("stored_filename ~ '^original[.][a-z0-9]{1,10}$'", name="ck_video_file"),
        sa.CheckConstraint("mime_type ~ '^video/[a-z0-9.+-]+$'", name="ck_video_mime"),
        sa.CheckConstraint(
            "file_size_bytes > 0 AND duration_ms > 0 AND width > 0 AND height > 0",
            name="ck_video_media",
        ),
        sa.CheckConstraint("fps > 0 AND fps < 'Infinity'::float8", name="ck_video_fps"),
        sa.CheckConstraint(
            "sampling_interval_seconds > 0 AND sampling_interval_seconds < 'Infinity'::float8",
            name="ck_video_interval",
        ),
        sa.CheckConstraint(
            "status IN ('queued','processing','completed','failed')", name="ck_video_status"
        ),
        sa.CheckConstraint(
            "processed_frame_count >= 0 AND (status <> 'queued' OR processed_frame_count = 0)",
            name="ck_video_progress",
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL) AND (error_code IS NULL OR error_code ~ '^[a-z][a-z0-9_]*$')",
            name="ck_video_error",
        ),
        sa.Index("ix_videos_uploaded_at_id", "uploaded_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    original_filename: Mapped[str] = mapped_column(sa.String(255))
    stored_filename: Mapped[str] = mapped_column(sa.String(19))
    storage_path: Mapped[str] = mapped_column(
        sa.Text, sa.Computed("'videos/' || id::text || '/' || stored_filename", persisted=True)
    )
    mime_type: Mapped[str] = mapped_column(sa.String(128))
    file_size_bytes: Mapped[int] = mapped_column(sa.BigInteger)
    duration_ms: Mapped[int] = mapped_column(sa.BigInteger)
    fps: Mapped[float | None]
    width: Mapped[int]
    height: Mapped[int]
    status: Mapped[str] = mapped_column(sa.String(16), server_default="queued")
    processed_frame_count: Mapped[int] = mapped_column(server_default="0")
    sampling_interval_seconds: Mapped[float]
    error_code: Mapped[str | None] = mapped_column(sa.String(64))
    uploaded_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), server_onupdate=sa.FetchedValue()
    )

    @classmethod
    def for_upload(cls, extension: str, **metadata: object) -> "Video":
        """Allocate the UUID before disk I/O. Supply a verified container extension."""
        if not re.fullmatch("[a-z0-9]{1,10}", extension):
            raise ValueError("Expected a lowercase container extension without a dot")
        return cls(id=uuid4(), stored_filename=f"original.{extension}", **metadata)

    @property
    def relative_path(self) -> str:
        """Mirror the generated database column before the first flush."""
        return f"videos/{self.id}/{self.stored_filename}"
