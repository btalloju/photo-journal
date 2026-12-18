from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import SourceType
from core.services import images
from core.services.ingestion.local import import_inbox, import_local_photo, import_uploaded_photo
from tests.fixtures.make_fixture_images import make_jpeg_with_gps, make_plain_jpeg

pytestmark = pytest.mark.asyncio


@pytest.fixture
def library_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "library"
    monkeypatch.setattr("core.services.storage.library_root", lambda: root)
    return root


async def test_import_local_photo_end_to_end(
    db_session: AsyncSession, tmp_path: Path, library_root: Path
) -> None:
    source = tmp_path / "inbox" / "beach.jpg"
    source.parent.mkdir(parents=True)
    make_jpeg_with_gps(source)

    photo = await import_local_photo(db_session, source)

    assert photo.source_type == SourceType.local
    assert photo.camera_make == "Fujifilm"
    assert photo.gps_lat is not None
    assert photo.thumb_path is not None
    assert (library_root / photo.thumb_path).exists()
    assert (library_root / photo.storage_path).exists()
    # the original is copied byte-for-byte, never re-encoded
    assert (library_root / photo.storage_path).read_bytes() == source.read_bytes()


async def test_import_local_photo_dedups_by_checksum(
    db_session: AsyncSession, tmp_path: Path, library_root: Path
) -> None:
    source = tmp_path / "inbox" / "dup.jpg"
    source.parent.mkdir(parents=True)
    make_plain_jpeg(source)

    first = await import_local_photo(db_session, source)
    second = await import_local_photo(db_session, source)

    assert first.id == second.id


async def test_import_local_photo_source_ref_relative_to_inbox(
    db_session: AsyncSession, tmp_path: Path, library_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = tmp_path / "my_inbox"
    inbox.mkdir()
    monkeypatch.setattr(
        "core.services.ingestion.local.get_settings",
        lambda: type("S", (), {"photo_inbox_path": str(inbox)})(),
    )
    source = inbox / "sub" / "shot.jpg"
    source.parent.mkdir(parents=True)
    make_plain_jpeg(source)

    photo = await import_local_photo(db_session, source)

    assert photo.source_ref == "sub/shot.jpg"


async def test_import_uploaded_photo_writes_into_inbox_and_imports(
    db_session: AsyncSession, tmp_path: Path, library_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = tmp_path / "inbox"
    monkeypatch.setattr(
        "core.services.ingestion.local.get_settings",
        lambda: type("S", (), {"photo_inbox_path": str(inbox)})(),
    )
    source = tmp_path / "browser-upload.jpg"
    make_jpeg_with_gps(source)
    content = source.read_bytes()

    photo = await import_uploaded_photo(db_session, "browser-upload.jpg", content)

    assert photo.camera_make == "Fujifilm"
    assert (inbox / "browser-upload.jpg").read_bytes() == content
    assert (library_root / photo.storage_path).read_bytes() == content


async def test_import_uploaded_photo_avoids_inbox_filename_collision(
    db_session: AsyncSession, tmp_path: Path, library_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = tmp_path / "inbox"
    monkeypatch.setattr(
        "core.services.ingestion.local.get_settings",
        lambda: type("S", (), {"photo_inbox_path": str(inbox)})(),
    )
    first_source = tmp_path / "a.jpg"
    make_plain_jpeg(first_source)
    second_source = tmp_path / "b.jpg"
    make_jpeg_with_gps(second_source)

    first = await import_uploaded_photo(db_session, "same-name.jpg", first_source.read_bytes())
    second = await import_uploaded_photo(db_session, "same-name.jpg", second_source.read_bytes())

    assert first.id != second.id
    assert len(list(inbox.glob("*same-name.jpg"))) == 2


async def test_import_inbox_scans_dedups_and_cleans_up(
    db_session: AsyncSession, tmp_path: Path, library_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    monkeypatch.setattr(
        "core.services.ingestion.local.get_settings",
        lambda: type("S", (), {"photo_inbox_path": str(inbox)})(),
    )
    make_jpeg_with_gps(inbox / "one.jpg")
    make_plain_jpeg(inbox / "two.jpg")
    (inbox / "notes.txt").write_text("not an image")

    result = await import_inbox(db_session)
    assert len(result.imported) == 2
    assert result.skipped_duplicates == 0

    # Successfully imported files are deleted from the inbox — the library,
    # not the inbox, is the durable copy, so keeping both wastes disk space.
    assert not (inbox / "one.jpg").exists()
    assert not (inbox / "two.jpg").exists()
    assert (inbox / "notes.txt").exists()  # non-images are left alone entirely

    # A file that duplicates an already-imported checksum is skipped, but still
    # cleaned up — the library already holds a copy of these bytes too.
    make_jpeg_with_gps(inbox / "one-again.jpg")
    result_again = await import_inbox(db_session)
    assert result_again.imported == []
    assert result_again.skipped_duplicates == 1
    assert not (inbox / "one-again.jpg").exists()


async def test_import_local_photo_supports_raw_extension(
    db_session: AsyncSession,
    tmp_path: Path,
    library_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real RAW files can't be synthesized in Python (rawpy is read-only) —
    the LibRaw decode itself is mocked (same seam as test_images.py), so this
    exercises everything around it: extension-based mime lookup (stdlib
    mimetypes doesn't know .cr2), content-addressed storage keeping the .cr2
    extension rather than falling back to .bin, and the photo row ending up
    with real dimensions."""
    monkeypatch.setattr(
        images, "_decode_raw_to_pil", lambda path: Image.new("RGB", (1200, 800), (10, 20, 30))
    )
    source = tmp_path / "inbox" / "shot.cr2"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"not a real RAW file -- decode is mocked above")

    photo = await import_local_photo(db_session, source)

    assert photo.mime_type == "image/x-canon-cr2"
    assert photo.storage_path.endswith(".cr2")
    assert photo.width == 1200
    assert photo.height == 800
    assert (library_root / photo.thumb_path).exists()


async def test_import_inbox_archives_raw_files_instead_of_importing_them(
    db_session: AsyncSession,
    tmp_path: Path,
    library_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A camera set to fine+RAW drops a matching .jpg alongside every .raf —
    the JPEG goes through the normal import (photo row + derivatives); the
    RAW is archived to an external folder and never gets a photo row at all."""
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    backup_dir = tmp_path / "raw_backup"
    monkeypatch.setattr(
        "core.services.ingestion.local.get_settings",
        lambda: type(
            "S", (), {"photo_inbox_path": str(inbox), "raw_backup_path": str(backup_dir)}
        )(),
    )
    make_jpeg_with_gps(inbox / "DSCF0001.jpg")
    (inbox / "DSCF0001.raf").write_bytes(b"pretend RAF bytes")

    result = await import_inbox(db_session)

    assert len(result.imported) == 1
    assert result.raw_backed_up == 1
    assert result.raw_skipped_existing == 0
    assert result.raw_skipped_unconfigured == 0
    assert not (inbox / "DSCF0001.jpg").exists()
    assert not (inbox / "DSCF0001.raf").exists()
    assert (backup_dir / "DSCF0001.raf").read_bytes() == b"pretend RAF bytes"


async def test_import_inbox_skips_raw_file_that_already_exists_in_backup_folder(
    db_session: AsyncSession,
    tmp_path: Path,
    library_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Never overwrites — the backup folder may hold files from an entirely
    separate, older workflow this app doesn't own, and camera filenames
    eventually wrap around (DSCF9999 -> DSCF0001)."""
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    backup_dir = tmp_path / "raw_backup"
    backup_dir.mkdir()
    (backup_dir / "DSCF0001.raf").write_bytes(b"an older, unrelated photo")
    monkeypatch.setattr(
        "core.services.ingestion.local.get_settings",
        lambda: type(
            "S", (), {"photo_inbox_path": str(inbox), "raw_backup_path": str(backup_dir)}
        )(),
    )
    (inbox / "DSCF0001.raf").write_bytes(b"a new, different photo")

    result = await import_inbox(db_session)

    assert result.raw_backed_up == 0
    assert result.raw_skipped_existing == 1
    # Left in the inbox — deleting it here would leave no copy of the new
    # photo anywhere, since the backup slot was already taken.
    assert (inbox / "DSCF0001.raf").exists()
    assert (backup_dir / "DSCF0001.raf").read_bytes() == b"an older, unrelated photo"


async def test_import_inbox_leaves_raw_files_alone_when_backup_path_unconfigured(
    db_session: AsyncSession,
    tmp_path: Path,
    library_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    monkeypatch.setattr(
        "core.services.ingestion.local.get_settings",
        lambda: type("S", (), {"photo_inbox_path": str(inbox), "raw_backup_path": ""})(),
    )
    (inbox / "DSCF0001.raf").write_bytes(b"pretend RAF bytes")

    result = await import_inbox(db_session)

    assert result.raw_backed_up == 0
    assert result.raw_skipped_unconfigured == 1
    assert (inbox / "DSCF0001.raf").exists()


async def test_import_inbox_missing_directory_returns_empty(
    db_session: AsyncSession, tmp_path: Path, library_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "core.services.ingestion.local.get_settings",
        lambda: type("S", (), {"photo_inbox_path": str(tmp_path / "nonexistent")})(),
    )

    result = await import_inbox(db_session)

    assert result.imported == []
    assert result.skipped_duplicates == 0
