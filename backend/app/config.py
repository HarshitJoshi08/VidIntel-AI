"""Validated host settings shared by the API and future processing services."""

from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
MAX_SAMPLES = 10_000
MIN_INTERVAL_SECONDS = 1e-6
MAX_INTERVAL_SECONDS = 1e9


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env",
        env_file_encoding="utf-8-sig",
        hide_input_in_errors=True,
        frozen=True,
        str_strip_whitespace=True,
    )

    frontend_origin: str = "http://localhost:5173"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    postgres_user: str = Field(default="vidintel", min_length=1)
    postgres_db: str = Field(default="vidintel", min_length=1)
    postgres_host: str = Field(default="127.0.0.1", min_length=1)
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_password: SecretStr = Field(repr=False, exclude=True)
    qdrant_url: HttpUrl = Field(default="http://127.0.0.1:6333", repr=False, exclude=True)
    qdrant_collection: str = Field(default="vidintel_frames", pattern=r"^[a-zA-Z0-9_-]{1,64}$")

    storage_dir: Path = Field(default=Path("storage"), repr=False, exclude=True)
    max_video_seconds: int = Field(default=20_000, ge=1, le=604_800)
    max_video_pixels: int = Field(default=33_177_600, ge=1, le=33_177_600)
    min_free_disk_mb: int = Field(default=256, ge=1, le=1_000_000)
    processing_timeout_seconds: int = Field(default=900, ge=1, le=86_400)
    max_upload_mb: int = Field(default=500, gt=0)
    adaptive_sampling: bool = False
    frame_interval_seconds: float = Field(
        default=2, ge=MIN_INTERVAL_SECONDS, le=MAX_INTERVAL_SECONDS, allow_inf_nan=False
    )
    search_min_score: float = Field(default=0.23, ge=0, le=1, allow_inf_nan=False)
    search_duplicate_window_seconds: float = Field(default=0, ge=0, allow_inf_nan=False)
    clip_model: Literal["ViT-B/32"] = "ViT-B/32"
    clip_device: Literal["cuda:0", "cpu"] = "cuda:0"
    clip_batch_size: int = Field(default=4, ge=1, le=8)
    clip_cache_dir: Path | None = Field(default=None, repr=False, exclude=True)

    def upload_interval(self, duration_ms: int) -> float:
        """Choose once per upload. Round up to FFmpeg's microsecond time base."""
        if not self.adaptive_sampling:
            return self.frame_interval_seconds
        step_us = (duration_ms * 1000 + MAX_SAMPLES - 1) // MAX_SAMPLES
        return max(1_000_000, step_us) / 1_000_000

    @field_validator("qdrant_url")
    @classmethod
    def require_service_origin(cls, url: HttpUrl) -> HttpUrl:
        if (
            url.username is not None
            or url.password is not None
            or url.path != "/"
            or url.query is not None
            or url.fragment is not None
        ):
            raise ValueError("Use a plain Qdrant HTTP(S) origin")
        return url

    @field_validator("frontend_origin")
    @classmethod
    def validate_origin(cls, value: str) -> str:
        """Require a single canonical browser origin, without credentials or a path."""
        url = HttpUrl(value)
        origin = str(url).removesuffix("/")
        if (
            value not in (origin, origin + "/")
            or url.host not in {"localhost", "127.0.0.1", "[::1]"}
            or url.username is not None
            or url.password is not None
            or url.path != "/"
            or url.query is not None
            or url.fragment is not None
            or "*" in value
        ):
            raise ValueError("Use a local HTTP(S) origin such as http://localhost:5173")
        return origin

    @field_validator("postgres_password")
    @classmethod
    def require_password(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("a nonblank password is required")
        return value

    @field_validator("storage_dir", "clip_cache_dir", mode="before")
    @classmethod
    def resolve_directory(cls, value: str | Path | None) -> Path | None:
        if value is None:
            return None
        if not str(value).strip():
            raise ValueError("a directory is required")
        try:
            path = (ROOT / Path(value).expanduser()).resolve()
        except (OSError, RuntimeError, ValueError):
            raise ValueError("Cannot resolve directory") from None
        if path == ROOT:
            raise ValueError("choose a separate directory")
        return path

    @property
    def videos_dir(self) -> Path:
        return self.storage_dir / "videos"

    @property
    def thumbnails_dir(self) -> Path:
        return self.storage_dir / "thumbnails"


def load_settings() -> Settings:
    """Report invalid field names without logging configuration values."""
    try:
        return Settings()
    except ValidationError as exc:
        # Extra dotenv keys and validator context can contain private input.
        issues = ", ".join(
            f"{loc[0].upper()} ({error['type']})"
            if (loc := error["loc"]) and loc[0] in Settings.model_fields
            else "unknown setting"
            for error in exc.errors(include_input=False, include_context=False)
        )
        raise RuntimeError(
            f"Check .env and environment variables against .env.example: {issues}"
        ) from None
    except (OSError, UnicodeError):
        raise RuntimeError(
            "Cannot read configuration. Check .env access and UTF-8 encoding."
        ) from None
