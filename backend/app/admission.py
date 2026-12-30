"""Per-application limits for expensive operations."""

from collections.abc import AsyncIterator
from threading import Lock
from typing import Literal

from fastapi import Request

from .limits import VideoError


class RequestSlots:
    def __init__(self):
        self.upload = Lock()
        self.search = Lock()
        self.process = Lock()


def single_request(operation: Literal["upload", "search", "process"]):
    async def admit(request: Request) -> AsyncIterator[None]:
        slot = getattr(request.app.state.slots, operation)
        if not slot.acquire(blocking=False):
            if operation == "process":
                raise VideoError(409, "Video processor busy. Retry later.")
            raise VideoError(429, f"Another {operation} is in progress. Retry shortly.")
        try:
            yield
        finally:
            slot.release()

    return admit
