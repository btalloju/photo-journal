from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import pytest
from mcp import ClientSession
from mcp.shared.memory import create_connected_server_and_client_session
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

import mcp_server.db as mcp_db
from mcp_server.main import mcp


@pytest.fixture
def mcp_env(engine: AsyncEngine, db_session: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """Points the MCP server's DB sessions at the same testcontainer the REST API
    integration tests use. Split out from the actual client connection (below)
    because `create_connected_server_and_client_session` opens an anyio task group,
    and anyio requires a task group's __aenter__/__aexit__ to happen in the same
    asyncio Task — which doesn't hold across a pytest-asyncio async-generator
    fixture's separate setup/teardown phases. Using it as a plain `async with`
    inside the test body instead keeps both ends in one task."""
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(mcp_db, "get_session_factory", lambda: session_factory)


@asynccontextmanager
async def mcp_client_session() -> AsyncGenerator[ClientSession, None]:
    """No HTTP, no bearer auth — just the tool/resource contract itself. Auth is
    tested separately in test_auth.py against the real ASGI app."""
    async with create_connected_server_and_client_session(
        mcp, raise_exceptions=True
    ) as client:
        yield client
