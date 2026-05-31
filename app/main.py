"""FastAPI app entry point.

ECS container runs this via uvicorn (see Dockerfile CMD). Local dev runs the
same module with `make dev` or `uvicorn app.main:app --reload`.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import __version__
from app.api.health import router as health_router
from app.api.v1.items import router as items_router
from app.config import get_settings
from app.core.logging import configure_logging
from app.database import dispose_engine


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    log = structlog.get_logger()
    log.info(
        "app.startup",
        environment=settings.environment,
        version=__version__,
    )
    try:
        yield
    finally:
        await dispose_engine()
        log.info("app.shutdown")


app = FastAPI(
    title="3-tiers-app backend",
    version=__version__,
    lifespan=lifespan,
)

app.include_router(health_router)
app.include_router(items_router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    log = structlog.get_logger()
    log.exception(
        "app.unhandled_exception",
        path=request.url.path,
        method=request.method,
        error=str(exc),
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )
