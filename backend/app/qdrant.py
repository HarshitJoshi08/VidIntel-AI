"""Shared REST client for the local Qdrant service."""

from qdrant_client import QdrantClient

from .config import Settings


def build_qdrant_client(settings: Settings) -> QdrantClient:
    """Defer network access until the first request to keep startup independent."""
    return QdrantClient(
        url=str(settings.qdrant_url),
        timeout=5,
        prefer_grpc=False,
        check_compatibility=False,
        trust_env=False,
    )
