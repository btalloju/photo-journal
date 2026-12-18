import uuid
from datetime import UTC, date, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session
from core.models import SourceType
from core.schemas import (
    ImportDriveRequest,
    ImportInboxResult,
    ImportLocalRequest,
    PhotoCreate,
    PhotoRead,
    PhotoUpdate,
    PickerSessionRead,
)
from core.services import photos
from core.services.ingestion.google_drive import import_drive_photo
from core.services.ingestion.google_photos import (
    create_picker_session,
    get_picker_session,
    import_selected_media,
)
from core.services.ingestion.local import import_inbox, import_local_photo, import_uploaded_photo
from core.services.photos import PhotoSort

router = APIRouter(prefix="/photos", tags=["photos"])


@router.get("")
async def list_photos(
    untagged: bool | None = None,
    no_post: bool | None = None,
    post_id: uuid.UUID | None = None,
    source: SourceType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    sort: PhotoSort = "imported_desc",
    limit: int | None = None,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
) -> list[PhotoRead]:
    return await photos.list_photos(
        session,
        untagged=untagged,
        no_post=no_post,
        post_id=post_id,
        source=source,
        date_from=date_from,
        date_to=date_to,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.post("", status_code=201)
async def create_photo(
    data: PhotoCreate, session: AsyncSession = Depends(get_session)
) -> PhotoRead:
    return await photos.create_photo(session, data)


@router.get("/download")
async def download_photos(
    photo_ids: list[str] = Query(...),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Zips the original file for each selected photo — the Library page's
    multi-select "Download" action. Registered ahead of GET /{photo_ref}
    below: both are single-segment GET routes, and FastAPI matches in
    registration order, so this would otherwise never be reached (every
    request would resolve as photo_ref="download" instead). GET with
    repeated query params, not a POST body, so the frontend can trigger it
    with a plain `<a download>` link — no JS blob-handling needed, same
    pattern as the single-photo "Download original" link elsewhere."""
    content = await photos.export_photos_zip(session, photo_ids)
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    filename = f"photojournal-export-{timestamp}.zip"
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{photo_ref}")
async def get_photo(photo_ref: str, session: AsyncSession = Depends(get_session)) -> PhotoRead:
    return await photos.get_photo(session, photo_ref)


@router.patch("/{photo_ref}")
async def update_photo(
    photo_ref: str, data: PhotoUpdate, session: AsyncSession = Depends(get_session)
) -> PhotoRead:
    return await photos.update_photo(session, photo_ref, data)


@router.delete("/{photo_ref}", status_code=204)
async def delete_photo(photo_ref: str, session: AsyncSession = Depends(get_session)) -> None:
    await photos.delete_photo(session, photo_ref)


@router.post("/import/local", status_code=201)
async def import_local(
    data: ImportLocalRequest, session: AsyncSession = Depends(get_session)
) -> PhotoRead:
    return await import_local_photo(session, Path(data.path))


@router.post("/import/inbox", status_code=200)
async def import_inbox_endpoint(session: AsyncSession = Depends(get_session)) -> ImportInboxResult:
    """Scans the whole configured inbox directory and imports everything new —
    the "Import from inbox" button on the Library page's Photos tab. Safe to call
    repeatedly; already-imported files are reported as skipped, not duplicated."""
    return await import_inbox(session)


@router.post("/upload", status_code=201)
async def upload_photo(
    file: UploadFile = File(...), session: AsyncSession = Depends(get_session)
) -> PhotoRead:
    """For files uploaded directly from the browser (e.g. the Post editor's Upload
    button) — the app writes them into the inbox and imports them itself, no manual
    file-system step required. See `import_uploaded_photo` for the pipeline."""
    content = await file.read()
    return await import_uploaded_photo(session, file.filename or "upload", content)


@router.post("/import/drive", status_code=201)
async def import_drive(
    data: ImportDriveRequest, session: AsyncSession = Depends(get_session)
) -> PhotoRead:
    return await import_drive_photo(
        session, data.file_id, cache_full_copy=data.cache_full_copy
    )


@router.post("/import/google-photos/session", status_code=201)
async def create_google_photos_session(
    session: AsyncSession = Depends(get_session),
) -> PickerSessionRead:
    raw = await create_picker_session(session)
    return PickerSessionRead(
        id=raw["id"],
        picker_uri=raw["pickerUri"],
        media_items_set=bool(raw.get("mediaItemsSet", False)),
    )


@router.get("/import/google-photos/session/{picker_session_id}")
async def get_google_photos_session(
    picker_session_id: str, session: AsyncSession = Depends(get_session)
) -> PickerSessionRead:
    """Per §3.3, the moment the session reports the user has finished picking
    (`mediaItemsSet`), download immediately — `baseUrl`s expire in ~60 minutes, so
    there is no separate 'confirm import' step to defer this to."""
    raw = await get_picker_session(session, picker_session_id)
    media_items_set = bool(raw.get("mediaItemsSet", False))
    imported = (
        await import_selected_media(session, picker_session_id) if media_items_set else []
    )
    return PickerSessionRead(
        id=str(raw["id"]),
        picker_uri=str(raw.get("pickerUri", "")),
        media_items_set=media_items_set,
        photos=imported,
    )
