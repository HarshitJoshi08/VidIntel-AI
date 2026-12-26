"""Synchronous PostgreSQL access for the Windows host."""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import Session

from .config import Settings


def build_engine(settings: Settings) -> Engine:
    """Create a lazy pool. URL.create accepts the original, unescaped password."""
    url = URL.create(
        "postgresql+psycopg",
        username=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        host=settings.postgres_host,
        port=settings.postgres_port,
        database=settings.postgres_db,
    )
    return create_engine(
        url,
        pool_size=2,
        max_overflow=1,
        pool_timeout=5,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
        hide_parameters=True,
    )


def get_session(request: Request) -> Iterator[Session]:
    """Close on every exit. Callers explicitly commit successful writes."""
    with Session(request.app.state.engine) as session:
        yield session
