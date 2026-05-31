"""Pytest configuration.

Tests run against an in-memory aiosqlite database so the suite has no external
dependency. The production app talks to PostgreSQL via asyncpg; the
SQLAlchemy ORM definitions are dialect-agnostic so this swap is safe for the
shape of code we test here.
"""
from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio

# Configure environment before app modules are imported.
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DB_HOST", "sqlite::memory:")
os.environ.setdefault(
    "DB_CREDENTIALS",
    '{"username":"test","password":"test","dbname":":memory:","port":0}',
)

from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.database import Base  # noqa: E402
from app.main import app  # noqa: E402


@pytest_asyncio.fixture(scope="function")
async def client() -> AsyncIterator[AsyncClient]:
    # Swap the production engine for an in-memory aiosqlite engine.
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app import database as db_module

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False)

    db_module._engine = engine  # type: ignore[attr-defined]
    db_module._session_factory = factory  # type: ignore[attr-defined]

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac

    await engine.dispose()
    db_module._engine = None  # type: ignore[attr-defined]
    db_module._session_factory = None  # type: ignore[attr-defined]
