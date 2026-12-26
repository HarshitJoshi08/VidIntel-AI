"""ASGI entry point. Importing this module requires no GPU or database."""

from fastapi import FastAPI

app = FastAPI(title="VidIntel AI")
