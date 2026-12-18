from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# .env lives at the repo root (sibling to backend/, frontend/, scripts/ — see §2),
# not inside backend/. An absolute path means this resolves correctly regardless of
# the caller's cwd (`uv run` from backend/, a script run from repo root, Docker's
# WORKDIR, etc.) — a relative ".env" would only work when cwd happens to be backend/.
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")

    postgres_user: str = "photojournal"
    postgres_password: str = "photojournal"
    postgres_db: str = "photojournal"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    photo_library_host_path: str = "./data/library"
    photo_inbox_path: str = "./data/inbox"
    # Where RAW files found in the inbox (e.g. Fujifilm's fine+RAW .raf
    # sidecar to each .jpg) get archived instead of being imported into the
    # app's own library — see ingestion/local.py::_archive_raw_file. Empty
    # by default: with nothing configured, RAW files are left untouched in
    # the inbox rather than silently deleted with no backup made.
    raw_backup_path: str = ""
    # Distinct from photo_library_host_path: that one is the container-internal
    # mount path (e.g. /data/library) the app actually reads files from. This is
    # the real path on the Mac's own filesystem, outside Docker entirely — used
    # only as a text hint in MCP tool responses so Claude Desktop's local file
    # access (a different, more mature code path than MCP image content, which
    # has shown intermittent mid-conversation failures) can read a photo
    # directly as a fallback. Empty by default; the mcp service sets it.
    photo_library_host_absolute_path: str = ""

    # Used to build absolute media URLs (e.g. MCP tools' thumbnail_url) since the
    # MCP server is a separate process/port from the API and can't infer this itself.
    api_base_url: str = "http://localhost:8000"

    mcp_api_token: str = "dev-token-change-me"
    # Comma-separated Host header values the MCP server accepts, beyond the SDK's
    # own localhost/127.0.0.1 defaults — needed because its DNS-rebinding
    # protection otherwise rejects any other hostname (e.g. a Caddy-fronted
    # domain like photo-journal.test) with "Invalid Host header".
    mcp_allowed_hosts: str = ""

    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    fernet_key: str = ""

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
