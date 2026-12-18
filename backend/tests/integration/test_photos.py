import io
import zipfile
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from core.errors import NotFoundError
from core.models import SourceType
from core.schemas import PhotoCreate, PhotoUpdate, PostCreate
from core.services import photos, posts
from core.services import search as search_service
from core.services import tags as tags_service

pytestmark = pytest.mark.asyncio


@pytest.fixture
def library_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "library"
    root.mkdir()
    monkeypatch.setattr("core.services.storage.library_root", lambda: root)
    return root


def _photo_data(**overrides: object) -> PhotoCreate:
    defaults = dict(
        source_type=SourceType.local,
        source_ref="inbox/img1.jpg",
        checksum_sha256="a" * 64,
        mime_type="image/jpeg",
        width=4000,
        height=3000,
    )
    defaults.update(overrides)
    return PhotoCreate(**defaults)


async def test_create_and_get_photo_by_id(db_session: AsyncSession) -> None:
    created = await photos.create_photo(db_session, _photo_data())
    assert len(created.short_code) == 4

    fetched = await photos.get_photo(db_session, str(created.id))
    assert fetched.id == created.id
    assert fetched.checksum_sha256 == "a" * 64


async def test_get_photo_by_short_code(db_session: AsyncSession) -> None:
    created = await photos.create_photo(db_session, _photo_data())

    fetched = await photos.get_photo(db_session, created.short_code.lower())
    assert fetched.id == created.id


async def test_get_photo_not_found_raises(db_session: AsyncSession) -> None:
    with pytest.raises(NotFoundError):
        await photos.get_photo(db_session, "ZZZZ")


async def test_list_photos_filters_by_source(db_session: AsyncSession) -> None:
    await photos.create_photo(db_session, _photo_data(checksum_sha256="b" * 64))
    await photos.create_photo(
        db_session,
        _photo_data(
            checksum_sha256="c" * 64,
            source_type=SourceType.google_drive,
            source_ref="drive-file-id",
        ),
    )

    local_only = await photos.list_photos(db_session, source=SourceType.local)
    assert all(p.source_type == SourceType.local for p in local_only)
    assert len(local_only) == 1


async def test_list_photos_paginates_when_limit_given(db_session: AsyncSession) -> None:
    for i in range(5):
        await photos.create_photo(db_session, _photo_data(checksum_sha256=f"{i}" * 64))

    unpaginated = await photos.list_photos(db_session)
    assert len(unpaginated) == 5

    first_page = await photos.list_photos(db_session, limit=2, offset=0)
    second_page = await photos.list_photos(db_session, limit=2, offset=2)
    assert len(first_page) == 2
    assert len(second_page) == 2
    assert {p.id for p in first_page}.isdisjoint({p.id for p in second_page})
    # Newest-first order (imported_at desc) is preserved across pages.
    assert [p.id for p in first_page] + [p.id for p in second_page] == [
        p.id for p in unpaginated[:4]
    ]


async def test_update_photo_sets_rating(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(db_session, _photo_data(checksum_sha256="l" * 64))

    updated = await photos.update_photo(db_session, str(photo.id), PhotoUpdate(rating=6.5))
    assert updated.rating == 6.5

    fetched = await photos.get_photo(db_session, str(photo.id))
    assert fetched.rating == 6.5


async def test_update_photo_sets_critique(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(db_session, _photo_data(checksum_sha256="p" * 64))

    updated = await photos.update_photo(
        db_session, str(photo.id), PhotoUpdate(critique_markdown="A strong silhouette shot.")
    )
    assert updated.critique_markdown == "A strong silhouette shot."

    fetched = await photos.get_photo(db_session, str(photo.id))
    assert fetched.critique_markdown == "A strong silhouette shot."


async def test_update_photo_sets_critique_title(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(db_session, _photo_data(checksum_sha256="q" * 64))

    updated = await photos.update_photo(
        db_session, str(photo.id), PhotoUpdate(critique_title="cat statue, tight portrait crop")
    )
    assert updated.critique_title == "cat statue, tight portrait crop"

    fetched = await photos.get_photo(db_session, str(photo.id))
    assert fetched.critique_title == "cat statue, tight portrait crop"


async def test_list_photos_sort_rating_nulls_last(db_session: AsyncSession) -> None:
    unrated = await photos.create_photo(db_session, _photo_data(checksum_sha256="m" * 64))
    rated = await photos.create_photo(db_session, _photo_data(checksum_sha256="n" * 64))
    await photos.update_photo(db_session, str(rated.id), PhotoUpdate(rating=8))

    desc = await photos.list_photos(db_session, sort="rating_desc")
    assert [p.id for p in desc] == [rated.id, unrated.id]

    asc = await photos.list_photos(db_session, sort="rating_asc")
    # Nulls last regardless of direction, not "smallest first" putting None first.
    assert [p.id for p in asc] == [rated.id, unrated.id]


async def test_find_photo_by_checksum(db_session: AsyncSession) -> None:
    created = await photos.create_photo(db_session, _photo_data(checksum_sha256="d" * 64))

    found = await photos.find_photo_by_checksum(db_session, "d" * 64)
    assert found is not None
    assert found.id == created.id

    missing = await photos.find_photo_by_checksum(db_session, "e" * 64)
    assert missing is None


async def test_get_photo_includes_tags_and_posts(db_session: AsyncSession) -> None:
    """PhotoRead didn't carry tags/posts at all until this was added — the
    Lightbox had no way to show either, and there was no way to see which
    post a photo belonged to short of opening that post directly."""
    photo = await photos.create_photo(db_session, _photo_data(checksum_sha256="f" * 64))
    await tags_service.add_tags(db_session, "photo", str(photo.id), ["silhouette", "backlit"])
    post = await posts.create_post(
        db_session, PostCreate(title="Golden Hour", post_date="2026-01-01")
    )
    await posts.add_photos_to_post(db_session, post.id, [photo.short_code])

    fetched = await photos.get_photo(db_session, str(photo.id))
    assert fetched.tags == ["backlit", "silhouette"]
    assert [p.title for p in fetched.posts] == ["Golden Hour"]

    listed = await photos.list_photos(db_session)
    assert listed[0].tags == ["backlit", "silhouette"]
    assert [p.title for p in listed[0].posts] == ["Golden Hour"]


async def test_get_photo_includes_original_local_path_when_configured(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Library UI's 'copy file path' affordance needs the real host path,
    not the container-internal one — same mechanism as MCP's medium_local_path
    (mcp_server/tools.py), just for the original rather than the medium."""
    photo = await photos.create_photo(
        db_session,
        _photo_data(checksum_sha256="j" * 64, storage_path="j1/j1.jpg"),
    )
    monkeypatch.setattr(
        "core.services.photos.get_settings",
        lambda: type("S", (), {"photo_library_host_absolute_path": "/Users/x/library"})(),
    )

    fetched = await photos.get_photo(db_session, str(photo.id))
    assert fetched.original_local_path == "/Users/x/library/j1/j1.jpg"


async def test_get_photo_original_local_path_none_when_unconfigured(
    db_session: AsyncSession,
) -> None:
    photo = await photos.create_photo(
        db_session, _photo_data(checksum_sha256="k" * 64, storage_path="k1/k1.jpg")
    )

    fetched = await photos.get_photo(db_session, str(photo.id))
    assert fetched.original_local_path is None


async def test_search_photos_includes_tags(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(
        db_session, _photo_data(checksum_sha256="g" * 64, camera_make="Fujifilm")
    )
    await tags_service.add_tags(db_session, "photo", str(photo.id), ["monochrome"])

    results = await search_service.search_photos(db_session, query="Fujifilm")
    assert len(results) == 1
    assert results[0].tags == ["monochrome"]


async def test_delete_photo_removes_row_and_files(
    db_session: AsyncSession, library_root: Path
) -> None:
    thumb = library_root / "h1" / "h1_thumb.jpg"
    medium = library_root / "h1" / "h1_medium.jpg"
    original = library_root / "h1" / "h1.jpg"
    thumb.parent.mkdir(parents=True)
    thumb.write_bytes(b"thumb")
    medium.write_bytes(b"medium")
    original.write_bytes(b"original")

    photo = await photos.create_photo(
        db_session,
        _photo_data(
            checksum_sha256="h" * 64,
            storage_path="h1/h1.jpg",
            thumb_path="h1/h1_thumb.jpg",
            medium_path="h1/h1_medium.jpg",
        ),
    )

    await photos.delete_photo(db_session, str(photo.id))

    with pytest.raises(NotFoundError):
        await photos.get_photo(db_session, str(photo.id))
    assert not thumb.exists()
    assert not medium.exists()
    assert not original.exists()


async def test_delete_photo_cascades_tags_and_post_links(db_session: AsyncSession) -> None:
    """The DB foreign keys are ondelete=CASCADE (models.py) -- this proves that
    actually holds against the live schema, not just the ORM declaration."""
    photo = await photos.create_photo(db_session, _photo_data(checksum_sha256="i" * 64))
    await tags_service.add_tags(db_session, "photo", str(photo.id), ["silhouette"])
    post = await posts.create_post(
        db_session, PostCreate(title="Cascade Test", post_date="2026-01-01")
    )
    await posts.add_photos_to_post(db_session, post.id, [photo.short_code])

    await photos.delete_photo(db_session, str(photo.id))

    still_there = await posts.get_post(db_session, post.id)
    assert still_there.photos == []


async def test_delete_photo_not_found_raises(db_session: AsyncSession) -> None:
    with pytest.raises(NotFoundError):
        await photos.delete_photo(db_session, "ZZZZ")


async def test_export_photos_zip_contains_originals_named_by_short_code(
    db_session: AsyncSession, library_root: Path
) -> None:
    original_1 = library_root / "e1" / "e1.jpg"
    original_1.parent.mkdir(parents=True)
    original_1.write_bytes(b"original bytes one")
    original_2 = library_root / "e2" / "e2.cr2"
    original_2.parent.mkdir(parents=True)
    original_2.write_bytes(b"original bytes two")

    photo_1 = await photos.create_photo(
        db_session, _photo_data(checksum_sha256="e" * 64, storage_path="e1/e1.jpg")
    )
    photo_2 = await photos.create_photo(
        db_session,
        _photo_data(
            checksum_sha256="f" * 64, source_ref="inbox/img2.cr2", storage_path="e2/e2.cr2"
        ),
    )

    zip_bytes = await photos.export_photos_zip(db_session, [str(photo_1.id), photo_2.short_code])

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zip_file:
        names = set(zip_file.namelist())
        assert names == {f"{photo_1.short_code}.jpg", f"{photo_2.short_code}.cr2"}
        assert zip_file.read(f"{photo_1.short_code}.jpg") == b"original bytes one"
        assert zip_file.read(f"{photo_2.short_code}.cr2") == b"original bytes two"


async def test_export_photos_zip_skips_refs_that_cannot_be_exported(
    db_session: AsyncSession, library_root: Path
) -> None:
    """A ref that doesn't resolve, a photo with no cached original
    (storage_path is nullable — e.g. an un-cached Drive import), and a photo
    whose original file is missing from disk are all skipped rather than
    failing the whole export."""
    uncached = await photos.create_photo(
        db_session, _photo_data(checksum_sha256="g" * 64, storage_path=None)
    )
    missing_file = await photos.create_photo(
        db_session,
        _photo_data(checksum_sha256="h" * 64, storage_path="zz/zz.jpg"),
    )

    zip_bytes = await photos.export_photos_zip(
        db_session, ["NOPE", uncached.short_code, missing_file.short_code]
    )

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zip_file:
        assert zip_file.namelist() == []
