"""Emit only explicitly selected operational fields, never raw request data."""

import json
import logging
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def create_logger(level: str) -> logging.Logger:
    # A lifespan-owned logger avoids root handler changes and duplicate emissions.
    logger = logging.Logger("vidintel", level)
    logger.addHandler(logging.StreamHandler())
    return logger


def emit(logger: logging.Logger, event: str, level: int = logging.INFO, **fields: object) -> None:
    if logger.isEnabledFor(level):
        logger.log(
            level,
            json.dumps(
                {
                    "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
                    "level": logging.getLevelName(level),
                    "event": event,
                    **fields,
                }
            ),
        )


class RequestLogging:
    """Time the entire ASGI call without reading or buffering media bodies."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        logger = scope["app"].state.logger
        request_id = uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        started = perf_counter()
        status = None

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        failed = False
        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            failed = True
            if status is not None:
                # Headers already sent. Abort the stream without exposing exception text.
                raise RuntimeError(f"Response failed for request {request_id}") from None
            response = JSONResponse({"detail": "Internal server error"}, status_code=500)
            await response(scope, receive, send_with_id)
        finally:
            method = scope["method"]
            if method not in {"GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"}:
                method = "OTHER"
            error = failed or status is None or status >= 500
            emit(
                logger,
                "request.failed" if error else "request.completed",
                logging.ERROR if error else logging.INFO,
                request_id=request_id,
                method=method,
                route=getattr(scope.get("route"), "path", None),
                status=status,
                duration_ms=round((perf_counter() - started) * 1000, 3),
            )
