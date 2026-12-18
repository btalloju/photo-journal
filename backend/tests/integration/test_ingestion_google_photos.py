from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import SourceType
from core.services.ingestion.google_photos import (
    create_picker_session,
    get_picker_session,
    import_selected_media,
)
from core.services.oauth_tokens import save_refresh_token
from tests.fixtures.make_fixture_images import make_plain_jpeg

pytestmark = pytest.mark.asyncio


@pytest.fixture
def library_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "library"
    monkeypatch.setattr("core.services.storage.library_root", lambda: root)
    return root


def _mock_picker_transport(image_bytes: bytes) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(200, json={"access_token": "fake-access-token"})
        if request.url.path == "/v1/sessions" and request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "id": "picker-session-1",
                    "pickerUri": "https://photos.google.com/picker/xyz",
                    "mediaItemsSet": False,
                },
            )
        if request.url.path == "/v1/sessions/picker-session-1":
            return httpx.Response(
                200, json={"id": "picker-session-1", "mediaItemsSet": True}
            )
        if request.url.path == "/v1/mediaItems":
            return httpx.Response(
                200,
                json={
                    "mediaItems": [
                        {
                            "id": "media-item-1",
                            "mediaFile": {
                                "baseUrl": "https://photos.example/media-item-1",
                                "mimeType": "image/jpeg",
                            },
                        }
                    ]
                },
            )
        if request.url.path == "/media-item-1=d":
            return httpx.Response(200, content=image_bytes)
        raise AssertionError(f"unexpected request: {request.url}")

    return httpx.MockTransport(handler)


async def test_create_and_poll_picker_session(db_session: AsyncSession) -> None:
    await save_refresh_token(db_session, "google_photos", "fake-refresh-token")

    async with httpx.AsyncClient(transport=_mock_picker_transport(b"unused")) as client:
        created = await create_picker_session(db_session, client)
        assert created["id"] == "picker-session-1"
        assert "pickerUri" in created

        polled = await get_picker_session(db_session, "picker-session-1", client=client)
        assert polled["mediaItemsSet"] is True


async def test_import_selected_media_downloads_immediately(
    db_session: AsyncSession, tmp_path: Path, library_root: Path
) -> None:
    await save_refresh_token(db_session, "google_photos", "fake-refresh-token")

    fixture_path = tmp_path / "source.jpg"
    make_plain_jpeg(fixture_path)
    image_bytes = fixture_path.read_bytes()

    async with httpx.AsyncClient(transport=_mock_picker_transport(image_bytes)) as client:
        imported = await import_selected_media(db_session, "picker-session-1", client=client)

    assert len(imported) == 1
    photo = imported[0]
    assert photo.source_type == SourceType.google_photos
    assert photo.source_ref == "media-item-1"
    # storage_path is required (never None) for this source, per §3.3
    assert photo.storage_path is not None
    assert (library_root / photo.storage_path).read_bytes() == image_bytes


async def test_import_selected_media_dedups_by_checksum(
    db_session: AsyncSession, tmp_path: Path, library_root: Path
) -> None:
    await save_refresh_token(db_session, "google_photos", "fake-refresh-token")

    fixture_path = tmp_path / "source.jpg"
    make_plain_jpeg(fixture_path)
    image_bytes = fixture_path.read_bytes()

    async with httpx.AsyncClient(transport=_mock_picker_transport(image_bytes)) as client:
        first = await import_selected_media(db_session, "picker-session-1", client=client)
        second = await import_selected_media(db_session, "picker-session-1", client=client)

    assert first[0].id == second[0].id
