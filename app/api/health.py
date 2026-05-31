"""Health and readiness endpoints.

- /health is a cheap liveness probe (no DB) used by the ECS container-level
  healthCheck (`curl -f http://localhost:8080/health`) and by the ALB target
  group's default health-check path (also `/health`).
- /ready is a readiness probe that pings the database. Use it from monitoring
  rather than from the ALB so a transient DB blip does not kill all targets.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.api.deps import db_session
from app.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health", status_code=status.HTTP_200_OK)
async def health() -> dict[str, str]:
    settings = get_settings()
    return {
        "status": "ok",
        "version": __version__,
        "environment": settings.environment,
    }


@router.get("/ready", status_code=status.HTTP_200_OK)
async def ready(session: AsyncSession = Depends(db_session)) -> dict[str, str]:
    await session.execute(text("SELECT 1"))
    return {"status": "ready"}
