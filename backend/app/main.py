"""ASGI entry point. Importing this module requires no GPU or database."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .config import load_settings


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    application.state.settings = load_settings()
    yield


app = FastAPI(title="VidIntel AI", lifespan=lifespan)
