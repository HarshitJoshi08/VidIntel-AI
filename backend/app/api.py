"""HTTP endpoints shared by the local API and versioned clients."""

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ApiException
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from .media import router as media_router
from .search import router as search_router
from .videos import router as videos_router

router = APIRouter(prefix="/api")
router.include_router(videos_router)
router.include_router(search_router)
router.include_router(media_router)


@router.get("/health")
@router.get("/v1/health")
async def health() -> dict[str, str]:
    """Check API liveness without probing databases or the GPU."""
    return {"status": "ok"}


class Readiness(BaseModel):
    ready: bool
    postgres: bool
    qdrant: bool


@router.get(
    "/v1/ready", responses={503: {"model": Readiness, "description": "Dependency unavailable"}}
)
def readiness(request: Request, response: Response) -> Readiness:
    """Check PostgreSQL and Qdrant connectivity without running model inference."""
    result = probe_services(request.app.state.engine, request.app.state.qdrant)
    response.headers["Cache-Control"] = "no-store"
    if not result.ready:
        response.status_code = 503
    return result


def probe_services(engine: Engine, client: QdrantClient) -> Readiness:
    """Check both services independently and report only availability."""
    try:
        with engine.connect() as connection:
            postgres = connection.scalar(text("SELECT 1")) == 1
    except (SQLAlchemyError, OSError):
        postgres = False

    try:
        client.get_collections()
        qdrant = True
    except (ApiException, ValueError, OSError):
        qdrant = False

    return Readiness(ready=postgres and qdrant, postgres=postgres, qdrant=qdrant)
