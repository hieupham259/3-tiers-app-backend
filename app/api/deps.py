from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session


async def db_session() -> AsyncIterator[AsyncSession]:
    async for session in get_session():
        yield session
