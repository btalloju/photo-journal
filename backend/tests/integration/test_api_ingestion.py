import uuid
from collections.abc import AsyncGenerator
from datetime import datetime
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

import api.routers.photos as photos_router
from api.main import app
from core.db import get_session
from core.models import SourceType
from core.schemas import PhotoRead
from tests.fixtures.make_fixture_images import make_jpeg_with_gps, make_plain_jpeg

pytestmark = pytest.mark.asyncio


@pytest.fixture
def library_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "library"
    monkeypatch.setattr("core.services.storage.library_root", lambda: root)
    return root


@pytest_asyncio.fixture
async def client(engine: AsyncEngine, db_session: None) -> AsyncGenerator[AsyncClient, None]:
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_session() -> AsyncGenerator[object, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def test_import_local_endpoint(
    client: AsyncClient, tmp_path: Path, library_root: Path
) -> None:
    source = tmp_path / "beach.jpg"
    make_plain_jpeg(source)

    resp = await client.post("/api/v1/photos/import/local", json={"path": str(source)})

    assert resp.status_code == 201, resp.text
    assert resp.json()["source_type"] == "local"


async def test_delete_photo_endpoint(
    client: AsyncClient, tmp_path: Path, library_root: Path
) -> None:
    source = tmp_path / "delete-me.jpg"
    make_plain_jpeg(source)
    created = await client.post("/api/v1/photos/import/local", json={"path": str(source)})
    photo_id = created.json()["id"]

    resp = await client.delete(f"/api/v1/photos/{photo_id}")
    assert resp.status_code == 204

    missing = await client.get(f"/api/v1/photos/{photo_id}")
    assert missing.status_code == 404


async def test_import_inbox_endpoint(
    client: AsyncClient, tmp_path: Path, library_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    monkeypatch.setattr(
        "core.services.ingestion.local.get_settings",
        lambda: type("S", (), {"photo_inbox_path": str(inbox)})(),
    )
    make_plain_jpeg(inbox / "one.jpg")
    make_jpeg_with_gps(inbox / "two.jpg")

    resp = await client.post("/api/v1/photos/import/inbox")

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["imported"]) == 2
    assert body["skipped_duplicates"] == 0


async def test_upload_photo_endpoint(
    client: AsyncClient, tmp_path: Path, library_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = tmp_path / "inbox"
    monkeypatch.setattr(
        "core.services.ingestion.local.get_settings",
        lambda: type("S", (), {"photo_inbox_path": str(inbox)})(),
    )
    source = tmp_path / "upload.jpg"
    make_jpeg_with_gps(source)

    resp = await client.post(
        "/api/v1/photos/upload",
        files={"file": ("upload.jpg", source.read_bytes(), "image/jpeg")},
    )

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["source_type"] == "local"
    assert body["camera_make"] == "Fujifilm"
    assert (inbox / "upload.jpg").exists()


async def test_import_drive_endpoint_calls_service(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Drive/Photos ingestion functions make real outbound HTTP calls, already
    covered directly (with a mocked transport) in test_ingestion_google_drive.py.
    Here we only verify the router wires the request body through correctly."""

    async def fake_import_drive_photo(
        session: object, file_id: str, *, cache_full_copy: bool = True
    ) -> PhotoRead:
        assert file_id == "drive-abc"
        assert cache_full_copy is False
        now = datetime.now()
        return PhotoRead.model_construct(
            id=uuid.uuid4(),
            source_type=SourceType.google_drive,
            source_ref=file_id,
            storage_path=None,
            checksum_sha256="x" * 64,
            mime_type="image/jpeg",
            width=10,
            height=10,
            taken_at=None,
            camera_make=None,
            camera_model=None,
            lens=None,
            focal_length_mm=None,
            aperture=None,
            shutter_speed=None,
            iso=None,
            gps_lat=None,
            gps_lng=None,
            short_code="ABCD",
            thumb_path=None,
            medium_path=None,
            lqip_base64=None,
            imported_at=now,
            created_at=now,
            updated_at=now,
        )

    monkeypatch.setattr(photos_router, "import_drive_photo", fake_import_drive_photo)

    resp = await client.post(
        "/api/v1/photos/import/drive",
        json={"file_id": "drive-abc", "cache_full_copy": False},
    )

    assert resp.status_code == 201, resp.text
    assert resp.json()["source_ref"] == "drive-abc"


async def test_google_photos_session_endpoints_call_service(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_create_picker_session(session: object) -> dict[str, str]:
        return {"id": "sess-1", "pickerUri": "https://photos.google.com/picker/x"}

    async def fake_get_picker_session(session: object, picker_session_id: str) -> dict[str, object]:
        assert picker_session_id == "sess-1"
        return {"id": "sess-1", "pickerUri": "https://x", "mediaItemsSet": False}

    monkeypatch.setattr(photos_router, "create_picker_session", fake_create_picker_session)
    monkeypatch.setattr(photos_router, "get_picker_session", fake_get_picker_session)

    created = await client.post("/api/v1/photos/import/google-photos/session")
    assert created.status_code == 201, created.text
    assert created.json()["id"] == "sess-1"

    polled = await client.get("/api/v1/photos/import/google-photos/session/sess-1")
    assert polled.status_code == 200
    assert polled.json()["media_items_set"] is False
    assert polled.json()["photos"] == []
