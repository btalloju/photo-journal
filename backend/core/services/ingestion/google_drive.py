import hashlib
import mimetypes
import tempfile
from pathlib import Path

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import SourceType
from core.schemas import PhotoCreate, PhotoRead
from core.services import images, photos, storage
from core.services.oauth_tokens import get_access_token

_PROVIDER = "google_drive"
_API_BASE = "https://www.googleapis.com/drive/v3"


async def _fetch_metadata(
    client: httpx.AsyncClient, access_token: str, file_id: str
) -> dict[str, str]:
    resp = await client.get(
        f"{_API_BASE}/files/{file_id}",
        params={"fields": "name,mimeType"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    resp.raise_for_status()
    metadata: dict[str, str] = resp.json()
    return metadata


async def _download_bytes(client: httpx.AsyncClient, access_token: str, file_id: str) -> bytes:
    resp = await client.get(
        f"{_API_BASE}/files/{file_id}",
        params={"alt": "media"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    resp.raise_for_status()
    return resp.content


async def import_drive_photo(
    session: AsyncSession,
    file_id: str,
    *,
    cache_full_copy: bool = True,
    client: httpx.AsyncClient | None = None,
) -> PhotoRead:
    """Downloads a Drive file's bytes and runs them through the same derivative/EXIF
    pipeline as local ingestion (§3.2). `cache_full_copy=False` keeps only the
    thumb/medium derivatives, not the full-resolution original, to save disk space —
    a per-import choice, per spec. `client` is injectable so tests can pass an
    `httpx.AsyncClient` backed by a `MockTransport` instead of hitting real Google APIs."""
    owns_client = client is None
    client = client or httpx.AsyncClient()
    try:
        access_token = await get_access_token(session, _PROVIDER, client)
        metadata = await _fetch_metadata(client, access_token, file_id)
        content = await _download_bytes(client, access_token, file_id)
    finally:
        if owns_client:
            await client.aclose()

    checksum = hashlib.sha256(content).hexdigest()
    existing = await photos.find_photo_by_checksum(session, checksum)
    if existing is not None:
        return existing

    mime_type = (
        metadata.get("mimeType")
        or mimetypes.guess_type(metadata.get("name", ""))[0]
        or "application/octet-stream"
    )
    library_root = storage.library_root()

    with tempfile.NamedTemporaryFile(suffix=storage.extension_for_mime(mime_type)) as tmp:
        tmp.write(content)
        tmp.flush()
        tmp_path = Path(tmp.name)

        derivatives = images.generate_derivatives(tmp_path, checksum)
        exif = images.extract_exif(tmp_path)

        storage_path = None
        if cache_full_copy:
            dest_path = storage.path_for_checksum(checksum, mime_type)
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(content)
            storage_path = str(dest_path.relative_to(library_root))

    data = PhotoCreate(
        source_type=SourceType.google_drive,
        source_ref=file_id,
        storage_path=storage_path,
        checksum_sha256=checksum,
        mime_type=mime_type,
        width=derivatives.width,
        height=derivatives.height,
        taken_at=exif.taken_at,
        camera_make=exif.camera_make,
        camera_model=exif.camera_model,
        lens=exif.lens,
        focal_length_mm=exif.focal_length_mm,
        aperture=exif.aperture,
        shutter_speed=exif.shutter_speed,
        iso=exif.iso,
        gps_lat=exif.gps_lat,
        gps_lng=exif.gps_lng,
        thumb_path=str(derivatives.thumb_path.relative_to(library_root)),
        medium_path=str(derivatives.medium_path.relative_to(library_root)),
        lqip_base64=derivatives.lqip_base64,
    )
    return await photos.create_photo(session, data)
