import io
import secrets
import string
import uuid
import zipfile
from collections.abc import Callable
from datetime import date, datetime
from typing import Any, Literal

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from core.errors import NotFoundError
from core.models import Photo, PhotoTag, Post, PostPhoto, SourceType, Tag
from core.schemas import PhotoCreate, PhotoPostSummary, PhotoRead, PhotoUpdate
from core.services import storage

# Library grid sort orders — date/time sorts nulls-last (undated imports don't
# jump to the front of a "newest first" list) and rating sorts unrated photos
# last for the same reason. "imported_desc" (newest imported first) is the
# long-standing default, unrelated to when the photo was actually taken.
PhotoSort = Literal[
    "imported_desc", "imported_asc", "taken_desc", "taken_asc", "rating_desc", "rating_asc"
]

_SHORT_CODE_ALPHABET = string.ascii_uppercase + string.digits
_SHORT_CODE_LENGTH = 4


async def _tags_for_photo(session: AsyncSession, photo_id: uuid.UUID) -> list[str]:
    # Duplicates core/services/tags.py::list_tag_names_for_photo rather than
    # importing it — tags.py imports resolve_photo from this module, so the
    # reverse import would be circular.
    names = (
        await session.scalars(
            select(Tag.name)
            .join(PhotoTag, PhotoTag.tag_id == Tag.id)
            .where(PhotoTag.photo_id == photo_id)
            .order_by(Tag.name)
        )
    ).all()
    return list(names)


async def _posts_for_photo(session: AsyncSession, photo_id: uuid.UUID) -> list[PhotoPostSummary]:
    rows = (
        await session.execute(
            select(Post.id, Post.title)
            .join(PostPhoto, PostPhoto.post_id == Post.id)
            .where(PostPhoto.photo_id == photo_id)
            .order_by(Post.post_date.desc())
        )
    ).all()
    return [PhotoPostSummary(id=row.id, title=row.title) for row in rows]


async def enrich_photo(session: AsyncSession, photo: Photo) -> PhotoRead:
    """Attaches tags and post-linkage — not part of a plain
    `PhotoRead.model_validate(photo)` since those come from separate joins."""
    base = PhotoRead.model_validate(photo)
    tags = await _tags_for_photo(session, photo.id)
    posts = await _posts_for_photo(session, photo.id)
    host_root = get_settings().photo_library_host_absolute_path
    original_local_path = (
        f"{host_root}/{photo.storage_path}" if host_root and photo.storage_path else None
    )
    return base.model_copy(
        update={"tags": tags, "posts": posts, "original_local_path": original_local_path}
    )


async def _generate_unique_short_code(session: AsyncSession) -> str:
    for _ in range(10):
        candidate = "".join(
            secrets.choice(_SHORT_CODE_ALPHABET) for _ in range(_SHORT_CODE_LENGTH)
        )
        existing = await session.scalar(select(Photo.id).where(Photo.short_code == candidate))
        if existing is None:
            return candidate
    raise RuntimeError("Could not generate a unique short_code after 10 attempts")


async def find_photo_by_checksum(session: AsyncSession, checksum_sha256: str) -> PhotoRead | None:
    """Ingestion sources (Phase 3) use this to dedup re-imports of the same file."""
    photo = await session.scalar(select(Photo).where(Photo.checksum_sha256 == checksum_sha256))
    if photo is None:
        return None
    return PhotoRead.model_validate(photo)


async def create_photo(session: AsyncSession, data: PhotoCreate) -> PhotoRead:
    short_code = await _generate_unique_short_code(session)
    photo = Photo(**data.model_dump(), short_code=short_code)
    session.add(photo)
    await session.commit()
    await session.refresh(photo)
    return PhotoRead.model_validate(photo)


async def resolve_photo(session: AsyncSession, photo_ref: str) -> Photo:
    """Resolve a photo by id (uuid) or short_code — the bridge for the 'use photo A1B2'
    chat UX (see MCP tools in Phase 4). Returns the ORM row for internal reuse."""
    photo: Photo | None = None
    try:
        photo_id = uuid.UUID(photo_ref)
    except ValueError:
        photo_id = None
    if photo_id is not None:
        photo = await session.get(Photo, photo_id)
    if photo is None:
        photo = await session.scalar(select(Photo).where(Photo.short_code == photo_ref.upper()))
    if photo is None:
        raise NotFoundError(f"No photo found for reference {photo_ref!r}")
    return photo


async def get_photo(session: AsyncSession, photo_ref: str) -> PhotoRead:
    photo = await resolve_photo(session, photo_ref)
    return await enrich_photo(session, photo)


_SORT_COLUMNS: dict[PhotoSort, Callable[[], ColumnElement[Any]]] = {
    "imported_desc": lambda: Photo.imported_at.desc(),
    "imported_asc": lambda: Photo.imported_at.asc(),
    "taken_desc": lambda: Photo.taken_at.desc().nulls_last(),
    "taken_asc": lambda: Photo.taken_at.asc().nulls_last(),
    "rating_desc": lambda: Photo.rating.desc().nulls_last(),
    "rating_asc": lambda: Photo.rating.asc().nulls_last(),
}


async def list_photos(
    session: AsyncSession,
    *,
    untagged: bool | None = None,
    no_post: bool | None = None,
    post_id: uuid.UUID | None = None,
    source: SourceType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    sort: PhotoSort = "imported_desc",
    limit: int | None = None,
    offset: int = 0,
) -> list[PhotoRead]:
    """limit/offset are opt-in (default: return everything) — the MCP tool
    reuses this same function and Claude generally wants the whole library in
    one call, not a page of it. The REST API's Library grid is the one caller
    that actually passes limit/offset, for pagination as the library grows."""
    stmt = select(Photo)
    if source is not None:
        stmt = stmt.where(Photo.source_type == source)
    if date_from is not None:
        stmt = stmt.where(Photo.taken_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to is not None:
        stmt = stmt.where(Photo.taken_at <= datetime.combine(date_to, datetime.max.time()))
    if untagged is True:
        stmt = stmt.where(~Photo.photo_tags.any())
    if no_post is True:
        stmt = stmt.where(
            ~select(PostPhoto.photo_id).where(PostPhoto.photo_id == Photo.id).exists()
        )
    if post_id is not None:
        stmt = stmt.where(
            select(PostPhoto.photo_id)
            .where(PostPhoto.photo_id == Photo.id, PostPhoto.post_id == post_id)
            .exists()
        )
    stmt = stmt.order_by(_SORT_COLUMNS[sort]())
    if limit is not None:
        stmt = stmt.offset(offset).limit(limit)
    photos = (await session.scalars(stmt)).all()
    return [await enrich_photo(session, p) for p in photos]


async def update_photo(session: AsyncSession, photo_ref: str, data: PhotoUpdate) -> PhotoRead:
    """Manual edits from the Lightbox (currently just `rating`) — distinct from
    the MCP-facing rate_photo tool, which is the same underlying update but
    reached by short_code/id resolution from a chat rather than a UI form."""
    photo = await resolve_photo(session, photo_ref)
    updates = data.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(photo, field, value)
    await session.commit()
    await session.refresh(photo)
    return await enrich_photo(session, photo)


async def delete_photo(session: AsyncSession, photo_ref: str) -> None:
    """Deletes the DB row (cascading to photo_tags/post_photos rows at the DB
    level — see the ondelete="CASCADE" foreign keys in models.py) and the
    actual files on disk (original + thumb + medium; lqip is stored inline as
    base64, no file to remove). Irreversible — there is no undo, and no MCP
    tool exposes this, matching delete_post not being agent-callable either."""
    photo = await resolve_photo(session, photo_ref)
    library_root = storage.library_root()
    paths = [photo.storage_path, photo.thumb_path, photo.medium_path]

    await session.delete(photo)
    await session.commit()

    for relative_path in paths:
        if relative_path is None:
            continue
        (library_root / relative_path).unlink(missing_ok=True)


async def export_photos_zip(session: AsyncSession, photo_refs: list[str]) -> bytes:
    """Zips the original file (never a derivative) for each photo — "the exact
    definition I uploaded", same guarantee as the Lightbox's "Download original"
    link, just for many photos at once. Each entry is named `{short_code}{ext}`;
    short_code is unique per photo so this can never collide.

    Best-effort, matching this codebase's general stance on partial data (see
    extract_exif): a ref that doesn't resolve, a photo with no cached original
    (e.g. an un-cached Drive import — storage_path is nullable), or a file
    missing from disk is silently skipped rather than failing the whole
    export — the caller only ever passes refs it just fetched from the API, so
    a skip here means the underlying file genuinely isn't available locally,
    not a typo to surface as an error."""
    library_root = storage.library_root()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as zip_file:
        for ref in photo_refs:
            try:
                photo = await resolve_photo(session, ref)
            except NotFoundError:
                continue
            if photo.storage_path is None:
                continue
            original_path = library_root / photo.storage_path
            if not original_path.is_file():
                continue
            arcname = f"{photo.short_code}{original_path.suffix}"
            zip_file.write(original_path, arcname=arcname)
    return buffer.getvalue()
