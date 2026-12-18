import base64
from pathlib import Path

import pytest
from pydantic import AnyUrl

from core.models import SourceType
from core.schemas import PhotoCreate
from core.services import photos as photos_service
from mcp_server.db import session_scope
from tests.fixtures.make_fixture_images import make_jpeg_with_gps
from tests.mcp.conftest import mcp_client_session

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("mcp_env")]


@pytest.fixture
def library_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "library"
    monkeypatch.setattr("core.services.storage.library_root", lambda: root)
    return root


async def test_photo_resource_returns_bytes_and_correct_mime_type(
    tmp_path: Path, library_root: Path
) -> None:
    fixture_path = tmp_path / "source.jpg"
    make_jpeg_with_gps(fixture_path)
    original_bytes = fixture_path.read_bytes()

    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/source.jpg",
                storage_path="ab/abcdef.jpg",
                checksum_sha256="f" * 64,
                mime_type="image/jpeg",
                width=800,
                height=600,
            ),
        )
        (library_root / "ab").mkdir(parents=True)
        (library_root / photo.storage_path).write_bytes(original_bytes)

    async with mcp_client_session() as client:
        result = await client.read_resource(AnyUrl(f"photo://{photo.short_code}"))

    assert len(result.contents) == 1
    content = result.contents[0]
    assert content.mimeType == "image/jpeg"
    # BlobResourceContents carries base64 text in `.blob`, not `.text`
    assert base64.b64decode(content.blob) == original_bytes
