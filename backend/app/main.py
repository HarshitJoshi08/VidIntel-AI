"""ASGI entry point. Importing this module requires no GPU or database."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .config import load_settings
from .database import build_engine
from .observability import RequestLogging, create_logger, emit


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    application.state.settings = load_settings()
    logger = create_logger(application.state.settings.log_level)
    application.state.logger = logger
    application.state.engine = build_engine(application.state.settings)
    emit(logger, "app.started")
    try:
        yield
    finally:
        application.state.engine.dispose()
        emit(logger, "app.stopped")


app = FastAPI(title="VidIntel AI", lifespan=lifespan)
app.add_middleware(RequestLogging)


@app.get("/api/v1/health")
async def health() -> dict[str, str]:
    """Check API liveness without probing databases or the GPU."""
    return {"status": "ok"}
