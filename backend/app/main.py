"""ASGI entry point. Importing this module requires no GPU or database."""

import re
from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .admission import RequestSlots
from .api import router
from .config import load_settings
from .database import build_engine
from .observability import RequestLogging, create_logger, emit
from .qdrant import build_qdrant_client
from .uploads import VideoError


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Validate configuration before allocating process-owned resources."""
    application.state.settings = load_settings()
    application.state.slots = RequestSlots()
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


LOCAL_AUTHORITY = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::([1-9][0-9]{0,4}))?")


class LocalBrowserPolicy:
    """Validate authority before trusting a same-origin browser request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        hosts = headers.getlist("host")
        host = hosts[0].lower() if len(hosts) == 1 else ""
        match = LOCAL_AUTHORITY.fullmatch(host)
        if not match or int(match[1] or 0) > 65535:
            response = JSONResponse({"detail": "Invalid host"}, 400)
            await RequestLogging(response)(scope, receive, send)
            return

        origins = headers.getlist("origin")
        if not origins:
            await self.app(scope, receive, send)
            return

        origin = scope["app"].state.settings.frontend_origin
        scheme = scope["scheme"]
        authority = host.removesuffix(":443" if scheme == "https" else ":80")
        preflight = scope["method"] == "OPTIONS" and "access-control-request-method" in headers
        if len(origins) != 1 or origins[0] not in (origin, f"{scheme}://{authority}"):
            response = JSONResponse(
                {"detail": "Request origin is not allowed."}, 400 if preflight else 403
            )
            await RequestLogging(response)(scope, receive, send)
            return

        cors = CORSMiddleware(
            self.app,
            allow_origins=[origin],
            allow_methods=["GET", "HEAD", "POST"],
            allow_headers=["Range", "If-Range"],
            expose_headers=[
                "Retry-After",
                "X-Request-ID",
                "Accept-Ranges",
                "Content-Range",
                "ETag",
            ],
        )
        await cors(scope, receive, send)


app = FastAPI(title="VidIntel AI", lifespan=lifespan)
app.include_router(router)
app.add_middleware(RequestLogging)
app.add_middleware(LocalBrowserPolicy)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    """Preserve the HTTP status without reflecting arbitrary exception details."""
    try:
        detail = HTTPStatus(exc.status_code).phrase
    except ValueError:
        detail = "Request failed"
    headers = {
        k: v
        for k, v in (exc.headers or {}).items()
        if k.lower() in {"allow", "retry-after", "www-authenticate"}
    }
    return JSONResponse({"detail": detail}, status_code=exc.status_code, headers=headers)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Keep user input and validator internals out of validation responses."""
    return JSONResponse({"detail": "Invalid request"}, status_code=422)


@app.exception_handler(VideoError)
async def video_error(request: Request, exc: VideoError) -> JSONResponse:
    return JSONResponse(
        {"detail": exc.detail},
        status_code=exc.status,
        headers={"Retry-After": "1"} if exc.status == 429 else None,
    )
