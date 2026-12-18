import hashlib
import tempfile
from pathlib import Path
from typing import TypedDict

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import SourceType
from core.schemas import PhotoCreate, PhotoRead
from core.services import images, photos, storage
from core.services.oauth_tokens import get_access_token

_PROVIDER = "google_photos"
_API_BASE = "https://photospicker.googleapis.com/v1"


class _MediaFile(TypedDict):
    baseUrl: str
    mimeType: str


class _MediaItem(TypedDict):
    id: str
    mediaFile: _MediaFile


async def create_picker_session(
    session: AsyncSession, client: httpx.AsyncClient | None = None
) -> dict[str, str]:
    """§3.3: the only supported way to reach a user's Google Photos library is the
    Picker API — the app cannot list/query the library directly. This creates a
    session; the caller shows `pickerUri` to the user in the browser."""
    owns_client = client is None
    client = client or httpx.AsyncClient()
    try:
        access_token = await get_access_token(session, _PROVIDER, client)
        resp = await client.post(
            f"{_API_BASE}/sessions", headers={"Authorization": f"Bearer {access_token}"}
        )
        resp.raise_for_status()
        result: dict[str, str] = resp.json()
        return result
    finally:
        if owns_client:
            await client.aclose()


async def get_picker_session(
    session: AsyncSession, picker_session_id: str, *, client: httpx.AsyncClient | None = None
) -> dict[str, object]:
    owns_client = client is None
    client = client or httpx.AsyncClient()
    try:
        access_token = await get_access_token(session, _PROVIDER, client)
        resp = await client.get(
            f"{_API_BASE}/sessions/{picker_session_id}",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        resp.raise_for_status()
        result: dict[str, object] = resp.json()
        return result
    finally:
        if owns_client:
            await client.aclose()


async def _list_selected_media_items(
    client: httpx.AsyncClient, access_token: str, picker_session_id: str
) -> list[_MediaItem]:
    resp = await client.get(
        f"{_API_BASE}/mediaItems",
        params={"sessionId": picker_session_id},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    resp.raise_for_status()
    items: list[_MediaItem] = resp.json().get("mediaItems", [])
    return items


async def import_selected_media(
    session: AsyncSession,
    picker_session_id: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> list[PhotoRead]:
    """Downloads every media item the user selected in a completed picker session.
    Per §3.3, `baseUrl` is short-lived (~60 min), so this downloads immediately —
    there is deliberately no code path here that defers the download to later.
    `storage_path` is always set for this source (never None), since the cached
    copy is the only copy the app will ever have a chance to make."""
    owns_client = client is None
    client = client or httpx.AsyncClient()
    try:
        access_token = await get_access_token(session, _PROVIDER, client)
        media_items = await _list_selected_media_items(client, access_token, picker_session_id)

        imported: list[PhotoRead] = []
        for item in media_items:
            media_file = item["mediaFile"]
            base_url = media_file["baseUrl"]
            mime_type = media_file.get("mimeType", "application/octet-stream")
            media_item_id = item["id"]

            download_resp = await client.get(f"{base_url}=d")
            download_resp.raise_for_status()
            content = download_resp.content

            imported.append(
                await _store_media_item(session, media_item_id, mime_type, content)
            )
    finally:
        if owns_client:
            await client.aclose()

    return imported


async def _store_media_item(
    session: AsyncSession, media_item_id: str, mime_type: str, content: bytes
) -> PhotoRead:
    checksum = hashlib.sha256(content).hexdigest()
    existing = await photos.find_photo_by_checksum(session, checksum)
    if existing is not None:
        return existing

    library_root = storage.library_root()
    dest_path = storage.path_for_checksum(checksum, mime_type)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_bytes(content)

    with tempfile.NamedTemporaryFile(suffix=storage.extension_for_mime(mime_type)) as tmp:
        tmp.write(content)
        tmp.flush()
        tmp_path = Path(tmp.name)
        derivatives = images.generate_derivatives(tmp_path, checksum)
        exif = images.extract_exif(tmp_path)

    data = PhotoCreate(
        source_type=SourceType.google_photos,
        source_ref=media_item_id,
        storage_path=str(dest_path.relative_to(library_root)),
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
