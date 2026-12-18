import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from core.errors import DuplicateTagNameError, NotFoundError
from core.models import SourceType
from core.schemas import PhotoCreate, PostCreate
from core.services import photos, posts, tags

pytestmark = pytest.mark.asyncio


async def test_add_tags_to_photo_dedups_existing(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/x.jpg",
            checksum_sha256="9" * 64,
            mime_type="image/jpeg",
            width=10,
            height=10,
        ),
    )

    first = await tags.add_tags(db_session, "photo", str(photo.id), ["backlight"])
    second = await tags.add_tags(db_session, "photo", str(photo.id), ["backlight"])

    assert [t.name for t in first] == ["backlight"]
    assert [t.name for t in second] == ["backlight"]

    all_tags = await tags.list_tags(db_session)
    assert len([t for t in all_tags if t.name == "backlight"]) == 1


async def test_add_tags_to_post(db_session: AsyncSession) -> None:
    post = await posts.create_post(
        db_session, PostCreate(title="Tagged Post", post_date="2026-01-01")
    )

    result = await tags.add_tags(db_session, "post", str(post.id), ["mood:calm"])
    assert result[0].name == "mood:calm"

    fetched = await posts.get_post(db_session, post.id)
    assert {t.name for t in fetched.tags} == {"mood:calm"}


async def test_remove_tags_from_photo_leaves_tag_intact(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/remove.jpg",
            checksum_sha256="a" * 64,
            mime_type="image/jpeg",
            width=10,
            height=10,
        ),
    )
    await tags.add_tags(db_session, "photo", str(photo.id), ["temp", "keep"])

    await tags.remove_tags(db_session, "photo", str(photo.id), ["temp"])

    fetched = await photos.get_photo(db_session, str(photo.id))
    assert fetched.tags == ["keep"]
    # The removed tag still exists in the system, just unlinked from this photo.
    assert "temp" in {t.name for t in await tags.list_tags(db_session)}


async def test_remove_tags_from_post(db_session: AsyncSession) -> None:
    post = await posts.create_post(
        db_session, PostCreate(title="Remove Tag Post", post_date="2026-01-01")
    )
    await tags.add_tags(db_session, "post", str(post.id), ["temp"])

    await tags.remove_tags(db_session, "post", str(post.id), ["temp"])

    fetched = await posts.get_post(db_session, post.id)
    assert fetched.tags == []


async def test_remove_tags_never_attached_is_a_noop(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/noop.jpg",
            checksum_sha256="b" * 64,
            mime_type="image/jpeg",
            width=10,
            height=10,
        ),
    )
    # Should not raise even though "nonexistent" was never created/attached.
    await tags.remove_tags(db_session, "photo", str(photo.id), ["nonexistent"])


async def test_rename_tag_by_name_and_by_id(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/rename.jpg",
            checksum_sha256="c" * 64,
            mime_type="image/jpeg",
            width=10,
            height=10,
        ),
    )
    [tag] = await tags.add_tags(db_session, "photo", str(photo.id), ["kitten"])

    renamed = await tags.rename_tag(db_session, "kitten", "cat")
    assert renamed.name == "cat"

    renamed_again = await tags.rename_tag(db_session, str(tag.id), "feline")
    assert renamed_again.name == "feline"

    fetched = await photos.get_photo(db_session, str(photo.id))
    assert fetched.tags == ["feline"]


async def test_rename_tag_rejects_collision(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/collision.jpg",
            checksum_sha256="d" * 64,
            mime_type="image/jpeg",
            width=10,
            height=10,
        ),
    )
    await tags.add_tags(db_session, "photo", str(photo.id), ["alpha", "beta"])

    with pytest.raises(DuplicateTagNameError):
        await tags.rename_tag(db_session, "alpha", "beta")


async def test_rename_tag_not_found_raises(db_session: AsyncSession) -> None:
    with pytest.raises(NotFoundError):
        await tags.rename_tag(db_session, "doesnotexist", "new-name")


async def test_delete_tag_cascades_from_all_photos_and_posts(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/delete.jpg",
            checksum_sha256="e" * 64,
            mime_type="image/jpeg",
            width=10,
            height=10,
        ),
    )
    post = await posts.create_post(
        db_session, PostCreate(title="Delete Tag Post", post_date="2026-01-01")
    )
    await tags.add_tags(db_session, "photo", str(photo.id), ["temp"])
    await tags.add_tags(db_session, "post", str(post.id), ["temp"])

    await tags.delete_tag(db_session, "temp")

    fetched_photo = await photos.get_photo(db_session, str(photo.id))
    fetched_post = await posts.get_post(db_session, post.id)
    assert fetched_photo.tags == []
    assert fetched_post.tags == []
    assert "temp" not in {t.name for t in await tags.list_tags(db_session)}


async def test_delete_tag_not_found_raises(db_session: AsyncSession) -> None:
    with pytest.raises(NotFoundError):
        await tags.delete_tag(db_session, "doesnotexist")


async def test_remove_photo_from_post_service(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/detach.jpg",
            checksum_sha256="f" * 64,
            mime_type="image/jpeg",
            width=10,
            height=10,
        ),
    )
    post = await posts.create_post(
        db_session,
        PostCreate(title="Detach Post", post_date="2026-01-01", photo_ids=[str(photo.id)]),
    )

    updated = await posts.remove_photo_from_post(db_session, post.id, photo.id)
    assert updated.photos == []

    # The photo itself is untouched — still resolvable, just not on this post.
    fetched_photo = await photos.get_photo(db_session, str(photo.id))
    assert fetched_photo.posts == []
