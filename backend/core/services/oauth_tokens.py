import httpx
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from core.models import OAuthToken

_TOKEN_URL = "https://oauth2.googleapis.com/token"


def _fernet() -> Fernet:
    key = get_settings().fernet_key
    if not key:
        raise RuntimeError(
            "FERNET_KEY is not set — required to encrypt OAuth refresh tokens at rest"
        )
    return Fernet(key.encode())


async def save_refresh_token(session: AsyncSession, provider: str, refresh_token: str) -> None:
    encrypted = _fernet().encrypt(refresh_token.encode())
    existing = await session.scalar(
        select(OAuthToken).where(OAuthToken.provider == provider)
    )
    if existing is not None:
        existing.encrypted_refresh_token = encrypted
    else:
        session.add(OAuthToken(provider=provider, encrypted_refresh_token=encrypted))
    await session.commit()


async def get_refresh_token(session: AsyncSession, provider: str) -> str | None:
    token = await session.scalar(select(OAuthToken).where(OAuthToken.provider == provider))
    if token is None:
        return None
    return _fernet().decrypt(token.encrypted_refresh_token).decode()


async def get_access_token(
    session: AsyncSession, provider: str, client: httpx.AsyncClient
) -> str:
    """Shared by Drive and Photos ingestion — both exchange a stored refresh token
    for a short-lived access token via the same Google token endpoint, regardless of
    which scope the refresh token was originally granted with."""
    refresh_token = await get_refresh_token(session, provider)
    if refresh_token is None:
        raise RuntimeError(
            f"No {provider} refresh token stored — complete the OAuth flow first"
        )
    settings = get_settings()
    resp = await client.post(
        _TOKEN_URL,
        data={
            "client_id": settings.google_oauth_client_id,
            "client_secret": settings.google_oauth_client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    resp.raise_for_status()
    access_token: str = resp.json()["access_token"]
    return access_token
