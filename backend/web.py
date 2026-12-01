"""Serve the circuit workspace and the reference laboratories from one port."""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .app.main import app as studio
from .main import app as reference


@asynccontextmanager
async def lifespan(_app):
    async with studio.router.lifespan_context(studio), reference.router.lifespan_context(reference):
        yield


startup = FastAPI(lifespan=lifespan)


async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        target = startup
    elif scope["path"].startswith("/api/v1/"):
        target = studio
    else:
        target = reference
    await target(scope, receive, send)
