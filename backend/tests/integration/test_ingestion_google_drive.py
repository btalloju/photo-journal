from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import SourceType
from core.services.ingestion.google_drive import import_drive_photo
from core.services.oauth_tokens import save_refresh_token
from tests.fixtures.make_fixture_images import make_jpeg_with_gps

pytestmark = pytest.mark.asyncio


@pytest.fixture
def library_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "library"
    monkeypatch.setattr("core.services.storage.library_root", lambda: root)
    return root


def _mock_drive_transport(image_bytes: bytes) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(200, json={"access_token": "fake-access-token"})
        if request.url.params.get("alt") == "media":
            return httpx.Response(200, content=image_bytes)
        if "/files/" in request.url.path:
            return httpx.Response(200, json={"name": "beach.jpg", "mimeType": "image/jpeg"})
        raise AssertionError(f"unexpected request: {request.url}")

    return httpx.MockTransport(handler)


async def test_import_drive_photo(
    db_session: AsyncSession, tmp_path: Path, library_root: Path
) -> None:
    await save_refresh_token(db_session, "google_drive", "fake-refresh-token")

    fixture_path = tmp_path / "source.jpg"
    make_jpeg_with_gps(fixture_path)
    image_bytes = fixture_path.read_bytes()

    async with httpx.AsyncClient(transport=_mock_drive_transport(image_bytes)) as client:
        photo = await import_drive_photo(
            db_session, "drive-file-id-123", client=client
        )

    assert photo.source_type == SourceType.google_drive
    assert photo.source_ref == "drive-file-id-123"
    assert photo.storage_path is not None
    assert (library_root / photo.storage_path).read_bytes() == image_bytes
    assert photo.camera_make == "Fujifilm"


async def test_import_drive_photo_without_caching_full_copy(
    db_session: AsyncSession, tmp_path: Path, library_root: Path
) -> None:
    await save_refresh_token(db_session, "google_drive", "fake-refresh-token")

    fixture_path = tmp_path / "source2.jpg"
    make_jpeg_with_gps(fixture_path)
    image_bytes = fixture_path.read_bytes()

    async with httpx.AsyncClient(transport=_mock_drive_transport(image_bytes)) as client:
        photo = await import_drive_photo(
            db_session, "drive-file-id-456", cache_full_copy=False, client=client
        )

    assert photo.storage_path is None
    assert photo.thumb_path is not None


async def test_import_drive_photo_dedups_by_checksum(
    db_session: AsyncSession, tmp_path: Path, library_root: Path
) -> None:
    await save_refresh_token(db_session, "google_drive", "fake-refresh-token")

    fixture_path = tmp_path / "source3.jpg"
    make_jpeg_with_gps(fixture_path)
    image_bytes = fixture_path.read_bytes()

    async with httpx.AsyncClient(transport=_mock_drive_transport(image_bytes)) as client:
        first = await import_drive_photo(db_session, "drive-file-id-789", client=client)
        second = await import_drive_photo(db_session, "drive-file-id-789", client=client)

    assert first.id == second.id


async def test_import_drive_photo_without_refresh_token_raises(
    db_session: AsyncSession, library_root: Path
) -> None:
    async with httpx.AsyncClient(
        transport=_mock_drive_transport(b"unused")
    ) as client:
        with pytest.raises(RuntimeError, match="refresh token"):
            await import_drive_photo(db_session, "some-file-id", client=client)
