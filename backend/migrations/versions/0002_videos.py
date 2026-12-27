"""Create video metadata and maintain update timestamps."""

import sqlalchemy as sa
from alembic import op

revision = "0002_videos"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "videos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("stored_filename", sa.String(length=19), nullable=False),
        sa.Column(
            "storage_path",
            sa.Text(),
            sa.Computed("'videos/' || id::text || '/' || stored_filename", persisted=True),
            nullable=False,
        ),
        sa.Column("mime_type", sa.String(length=128), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("duration_ms", sa.BigInteger(), nullable=False),
        sa.Column("fps", sa.Double(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="queued", nullable=False),
        sa.Column("processed_frame_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("sampling_interval_seconds", sa.Double(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL) AND (error_code IS NULL OR error_code ~ '^[a-z][a-z0-9_]*$')",
            name="ck_video_error",
        ),
        sa.CheckConstraint("fps > 0 AND fps < 'Infinity'::float8", name="ck_video_fps"),
        sa.CheckConstraint("mime_type ~ '^video/[a-z0-9.+-]+$'", name="ck_video_mime"),
        sa.CheckConstraint("original_filename ~ '[^[:space:]]'", name="ck_video_name"),
        sa.CheckConstraint(
            "processed_frame_count >= 0 AND (status <> 'queued' OR processed_frame_count = 0)",
            name="ck_video_progress",
        ),
        sa.CheckConstraint(
            "sampling_interval_seconds > 0 AND sampling_interval_seconds < 'Infinity'::float8",
            name="ck_video_interval",
        ),
        sa.CheckConstraint(
            "status IN ('queued','processing','completed','failed')", name="ck_video_status"
        ),
        sa.CheckConstraint("stored_filename ~ '^original[.][a-z0-9]{1,10}$'", name="ck_video_file"),
        sa.CheckConstraint(
            "file_size_bytes > 0 AND duration_ms > 0 AND width > 0 AND height > 0",
            name="ck_video_media",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_videos_uploaded_at_id", "videos", ["uploaded_at", "id"], unique=False)

    op.execute("""
        CREATE FUNCTION vidintel_touch_video() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER videos_updated_at BEFORE UPDATE ON videos
        FOR EACH ROW EXECUTE FUNCTION vidintel_touch_video()
    """)


def downgrade() -> None:
    """Refuse to discard uploaded video metadata."""
    op.execute("LOCK TABLE videos IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM videos) THEN
                RAISE EXCEPTION 'Cannot downgrade a nonempty videos table';
            END IF;
        END $$
    """)
    op.drop_table("videos")
    op.execute("DROP FUNCTION vidintel_touch_video()")
