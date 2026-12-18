from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session_factory


@asynccontextmanager
async def session_scope() -> AsyncGenerator[AsyncSession, None]:
    """One session per MCP tool call — MCP has no per-request DI like FastAPI's
    `Depends`, so each tool function opens its own session via this helper."""
    async with get_session_factory()() as session:
        yield session
