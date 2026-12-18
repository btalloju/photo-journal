import hashlib
import mimetypes
import shutil
import uuid
from pathlib import Path
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from core.models import SourceType
from core.schemas import ImportInboxResult, PhotoCreate, PhotoRead
from core.services import images, photos, storage

_CHUNK_SIZE = 1024 * 1024
_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff"}


def _sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_ref_for(source_path: Path) -> str:
    """§3: source_ref is 'local relative path' — relative to the configured inbox,
    falling back to just the filename if the path isn't under it (e.g. a file passed
    directly to the CLI script rather than picked up from the watch folder)."""
    inbox_root = Path(get_settings().photo_inbox_path)
    try:
        return str(source_path.relative_to(inbox_root))
    except ValueError:
        return source_path.name


async def import_local_photo(session: AsyncSession, source_path: Path) -> PhotoRead:
    """Copies (never moves) `source_path` into the content-addressed library root,
    generates derivatives, extracts EXIF, and inserts a `photos` row. Re-importing a
    file with the same checksum returns the existing photo instead of duplicating it."""
    checksum = _sha256_of_file(source_path)

    existing = await photos.find_photo_by_checksum(session, checksum)
    if existing is not None:
        return existing

    mime_type, _ = mimetypes.guess_type(source_path.name)
    mime_type = (
        mime_type or storage.mime_for_extension(source_path.suffix) or "application/octet-stream"
    )

    dest_path = storage.path_for_checksum(checksum, mime_type)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if not dest_path.exists():
        shutil.copyfile(source_path, dest_path)

    exif = images.extract_exif(dest_path)
    derivatives = images.generate_derivatives(dest_path, checksum)
    library_root = storage.library_root()

    data = PhotoCreate(
        source_type=SourceType.local,
        source_ref=_source_ref_for(source_path),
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


_RawArchiveOutcome = Literal["backed_up", "skipped_existing", "unconfigured"]


def _archive_raw_file(source_path: Path) -> _RawArchiveOutcome:
    """Copies a RAW file straight to the external RAW backup folder (see
    core/config.py::raw_backup_path) instead of running it through the app's
    own import pipeline. Fujifilm's fine+RAW shooting mode drops a matching
    .jpg alongside every .raf — that JPEG is what gets fully imported (photo
    row, thumb/medium derivatives, the works); the RAW is kept only as an
    off-app archival copy, never given its own photo row. Never overwrites an
    existing file at the destination — camera filenames eventually wrap
    around (DSCF9999 -> DSCF0001), and this folder already holds RAW files
    from a separate, older workflow this app doesn't own."""
    backup_root = get_settings().raw_backup_path
    if not backup_root:
        return "unconfigured"
    dest_dir = Path(backup_root)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / source_path.name
    if dest.exists():
        return "skipped_existing"
    shutil.copyfile(source_path, dest)
    return "backed_up"


async def import_inbox(session: AsyncSession) -> ImportInboxResult:
    """Scans the configured inbox directory (non-recursive) and imports every
    image file found. Safe to call repeatedly — files already imported (by
    checksum) are counted as skipped rather than re-imported or duplicated.
    RAW files (see images.RAW_EXTENSIONS) are handled separately from
    everything else here — see _archive_raw_file — rather than going through
    the normal import pipeline at all.

    Unlike `import_local_photo` (which never deletes its source — it may be
    pointed at an arbitrary path outside the inbox entirely), this deletes each
    inbox file once its durable copy is confirmed to exist elsewhere, whether
    that copy was just made or already existed. Otherwise every photo ever
    imported through the inbox permanently exists twice on disk, doubling
    storage for no benefit — the library (or, for RAW files, the backup
    folder), not the inbox, is the durable copy. A RAW file is only ever
    deleted from the inbox once it's actually been copied out — never on
    "skipped_existing" or "unconfigured", since deleting it then would leave
    no copy anywhere at all."""
    inbox_root = Path(get_settings().photo_inbox_path)
    imported: list[PhotoRead] = []
    skipped = 0
    raw_backed_up = 0
    raw_skipped_existing = 0
    raw_skipped_unconfigured = 0

    if inbox_root.exists():
        for path in sorted(inbox_root.iterdir()):
            if not path.is_file():
                continue
            suffix = path.suffix.lower()

            if suffix in images.RAW_EXTENSIONS:
                outcome = _archive_raw_file(path)
                if outcome == "backed_up":
                    raw_backed_up += 1
                    path.unlink()
                elif outcome == "skipped_existing":
                    raw_skipped_existing += 1
                else:
                    raw_skipped_unconfigured += 1
                continue

            if suffix not in _IMAGE_EXTENSIONS:
                continue
            checksum = _sha256_of_file(path)
            if await photos.find_photo_by_checksum(session, checksum) is not None:
                skipped += 1
                path.unlink()
                continue
            imported.append(await import_local_photo(session, path))
            path.unlink()

    return ImportInboxResult(
        imported=imported,
        skipped_duplicates=skipped,
        raw_backed_up=raw_backed_up,
        raw_skipped_existing=raw_skipped_existing,
        raw_skipped_unconfigured=raw_skipped_unconfigured,
    )


async def import_uploaded_photo(
    session: AsyncSession, filename: str, content: bytes
) -> PhotoRead:
    """For files uploaded directly through the browser (no path on the server's
    filesystem yet) rather than picked up from the watch folder. Writes the bytes
    into the configured inbox first — so the inbox still reflects everything ever
    imported, consistent with the watch-folder story — then reuses the exact same
    checksum/derivative/EXIF pipeline as `import_local_photo`."""
    inbox_root = Path(get_settings().photo_inbox_path)
    inbox_root.mkdir(parents=True, exist_ok=True)

    dest = inbox_root / filename
    if dest.exists():
        dest = inbox_root / f"{uuid.uuid4().hex}_{filename}"
    dest.write_bytes(content)

    return await import_local_photo(session, dest)
