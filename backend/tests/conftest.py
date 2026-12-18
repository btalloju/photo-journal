import os
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from testcontainers.postgres import PostgresContainer

from core.config import Settings, get_settings

BACKEND_ROOT = Path(__file__).resolve().parents[1]

# Tests must never read the developer's real repo-root .env (Settings points at
# it by absolute path): doing so leaked real secrets like FERNET_KEY into test
# runs, and hid tests that silently depended on them, which then failed in CI
# where no .env exists. pydantic-settings reads model_config at instantiation,
# so clearing env_file here (before any Settings() is cached) is enough.
# FERNET_KEY gets a throwaway per-run key instead; env vars beat env_file.
Settings.model_config["env_file"] = None
os.environ["FERNET_KEY"] = Fernet.generate_key().decode()
get_settings.cache_clear()

# Tables written by tests, truncated between tests. section_templates is deliberately
# excluded — it holds the migration's seeded defaults (my_notes, tips_to_improve) that
# tests rely on existing throughout the whole run.
_MUTABLE_TABLES = [
    "post_sections",
    "post_tags",
    "post_photos",
    "photo_tags",
    "posts",
    "tags",
    "photos",
    "oauth_tokens",
]


def _to_asyncpg_url(sync_url: str) -> str:
    return sync_url.replace("postgresql+psycopg2://", "postgresql+asyncpg://").replace(
        "postgresql://", "postgresql+asyncpg://"
    )


@pytest.fixture(scope="session")
def postgres_container() -> PostgresContainer:
    with PostgresContainer("postgres:16") as container:
        yield container


@pytest.fixture(scope="session")
def database_url(postgres_container: PostgresContainer) -> str:
    return _to_asyncpg_url(postgres_container.get_connection_url())


@pytest.fixture(scope="session")
def _migrated(database_url: str) -> None:
    """Runs real Alembic migrations against the container — not Base.metadata.create_all(),
    which would silently skip the extensions/triggers/seed data that only exist in
    migrations (see core/services/__init__.py's service-layer contract notes)."""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")


@pytest_asyncio.fixture
async def engine(database_url: str, _migrated: None) -> AsyncGenerator[AsyncEngine, None]:
    """Function-scoped (not session-scoped): asyncpg connections are bound to the
    event loop they were created in, and pytest-asyncio gives each test function its
    own loop by default. A session-scoped engine's pooled connections would then be
    reused across loops and blow up with 'attached to a different loop' errors."""
    eng = create_async_engine(database_url)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db_session(engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """Service functions commit their own work (see core/services/__init__.py's
    contract), so there's nothing left to roll back here — just close the session
    and truncate the mutable tables for the next test."""
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session

    async with engine.begin() as conn:
        tables = ", ".join(_MUTABLE_TABLES)
        await conn.exec_driver_sql(f"TRUNCATE TABLE {tables} RESTART IDENTITY CASCADE")
