"""ASGI entry point. Importing this module requires no GPU or database."""

from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager

from fastapi import FastAPI

from .config import load_settings
from .database import build_engine
from .observability import RequestLogging, create_logger, emit
from .qdrant import build_qdrant_client


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    application.state.settings = load_settings()
    logger = create_logger(application.state.settings.log_level)
    application.state.logger = logger
    with ExitStack() as resources:
        resources.callback(emit, logger, "app.stopped")
        application.state.engine = build_engine(application.state.settings)
        resources.callback(application.state.engine.dispose)
        application.state.qdrant = build_qdrant_client(application.state.settings)
        resources.callback(application.state.qdrant.close)
        emit(logger, "app.started")
        yield


app = FastAPI(title="VidIntel AI", lifespan=lifespan)
app.add_middleware(RequestLogging)


@app.get("/api/v1/health")
async def health() -> dict[str, str]:
    """Check API liveness without probing databases or the GPU."""
    return {"status": "ok"}
