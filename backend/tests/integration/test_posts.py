import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.errors import EmbeddedPhotoCritiqueError, NotFoundError
from core.models import SectionTemplate, SourceType
from core.schemas import PhotoCreate, PostCreate, PostUpdate, SectionTemplateCreate
from core.services import photos, posts, section_templates
from core.services import tags as tags_service

pytestmark = pytest.mark.asyncio


async def _make_photo(session: AsyncSession, checksum: str) -> str:
    photo = await photos.create_photo(
        session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref=f"inbox/{checksum}.jpg",
            checksum_sha256=checksum,
            mime_type="image/jpeg",
            width=100,
            height=100,
        ),
    )
    return str(photo.id)


async def _ensure_ai_notes_template(session: AsyncSession) -> None:
    """Unlike my_notes/tips_to_improve, ai_notes isn't seeded by the initial
    migration — it was created ad hoc via create_section_template in real
    usage. Tests exercising ai_notes-specific behavior create it themselves;
    idempotent since section_templates isn't truncated between tests (see
    conftest.py's _MUTABLE_TABLES comment), so a later test would otherwise
    hit a duplicate-key error on the second creation attempt."""
    existing = await session.scalar(
        select(SectionTemplate).where(SectionTemplate.key == "ai_notes")
    )
    if existing is not None:
        return
    await section_templates.create_section_template(
        session, SectionTemplateCreate(key="ai_notes", label="AI Notes", position=2)
    )


async def test_create_post_with_photos_sections_and_tags(db_session: AsyncSession) -> None:
    photo_id = await _make_photo(db_session, "1" * 64)

    created = await posts.create_post(
        db_session,
        PostCreate(
            title="Golden Hour",
            post_date="2026-01-01",
            photo_ids=[photo_id],
            sections={"my_notes": "Warm light, backlit portrait."},
            tags=["backlight", "portrait"],
        ),
    )

    assert created.slug == "golden-hour"
    assert len(created.photos) == 1
    assert len(created.sections) == 1
    assert {t.name for t in created.tags} == {"backlight", "portrait"}


async def test_get_post_enriches_nested_photos(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A post's photos come from raw ORM rows (post.post_photos), not
    core.services.photos.list_photos/get_photo — without going through
    enrich_photo explicitly, tags/posts/original_local_path silently stayed
    at PhotoRead's empty defaults whenever a photo was viewed via a post
    (PostEditor's Lightbox) instead of the Library grid."""
    monkeypatch.setattr(
        "core.services.photos.get_settings",
        lambda: type("S", (), {"photo_library_host_absolute_path": "/Users/x/library"})(),
    )
    photo = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/m1.jpg",
            checksum_sha256="m" * 64,
            mime_type="image/jpeg",
            width=100,
            height=100,
            storage_path="m1/m1.jpg",
        ),
    )
    await tags_service.add_tags(db_session, "photo", str(photo.id), ["silhouette"])

    created = await posts.create_post(
        db_session,
        PostCreate(title="Enrichment Check", post_date="2026-01-01", photo_ids=[str(photo.id)]),
    )

    [nested] = created.photos
    assert nested.tags == ["silhouette"]
    assert [p.title for p in nested.posts] == ["Enrichment Check"]
    assert nested.original_local_path == "/Users/x/library/m1/m1.jpg"


async def test_create_post_slug_collision_gets_suffix(db_session: AsyncSession) -> None:
    first = await posts.create_post(
        db_session, PostCreate(title="Same Title", post_date="2026-01-01")
    )
    second = await posts.create_post(
        db_session, PostCreate(title="Same Title", post_date="2026-01-02")
    )
    assert first.slug == "same-title"
    assert second.slug == "same-title-2"


async def test_get_post_not_found(db_session: AsyncSession) -> None:
    with pytest.raises(NotFoundError):
        await posts.get_post(db_session, uuid.uuid4())


async def test_update_post(db_session: AsyncSession) -> None:
    created = await posts.create_post(
        db_session, PostCreate(title="Draft Post", post_date="2026-01-01")
    )
    updated = await posts.update_post(db_session, created.id, PostUpdate(title="Renamed Post"))
    assert updated.title == "Renamed Post"


async def test_update_post_section_replace_and_append(db_session: AsyncSession) -> None:
    created = await posts.create_post(
        db_session, PostCreate(title="Section Post", post_date="2026-01-01")
    )
    await posts.update_post_section(db_session, created.id, "my_notes", "First line.")
    result = await posts.update_post_section(
        db_session, created.id, "my_notes", "Second line.", mode="append"
    )
    assert result.content_markdown == "First line.\n\nSecond line."

    replaced = await posts.update_post_section(
        db_session, created.id, "my_notes", "Replaced.", mode="replace"
    )
    assert replaced.content_markdown == "Replaced."


async def test_update_post_section_rejects_embedded_photo_critique(
    db_session: AsyncSession,
) -> None:
    await _ensure_ai_notes_template(db_session)
    created = await posts.create_post(
        db_session, PostCreate(title="Guard Post", post_date="2026-01-01")
    )
    photo_id = await _make_photo(db_session, "3" * 64)
    updated = await posts.add_photos_to_post(db_session, created.id, [photo_id])
    code = updated.photos[0].short_code

    with pytest.raises(EmbeddedPhotoCritiqueError):
        await posts.update_post_section(
            db_session, created.id, "ai_notes", f"### {code} — a photo\n\nSome critique text."
        )


async def test_update_post_section_allows_unrelated_heading_text(
    db_session: AsyncSession,
) -> None:
    await _ensure_ai_notes_template(db_session)
    created = await posts.create_post(
        db_session, PostCreate(title="Unrelated Heading Post", post_date="2026-01-01")
    )
    result = await posts.update_post_section(
        db_session, created.id, "ai_notes", "### Not a code — just a regular heading"
    )
    assert "Not a code" in result.content_markdown


async def test_create_post_rejects_embedded_photo_critique(db_session: AsyncSession) -> None:
    await _ensure_ai_notes_template(db_session)
    photo = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/guard.jpg",
            checksum_sha256="5" * 64,
            mime_type="image/jpeg",
            width=100,
            height=100,
        ),
    )
    with pytest.raises(EmbeddedPhotoCritiqueError):
        await posts.create_post(
            db_session,
            PostCreate(
                title="Guard Create Post",
                post_date="2026-01-01",
                photo_ids=[str(photo.id)],
                sections={"ai_notes": f"### {photo.short_code} — a photo\n\nSome critique text."},
            ),
        )


async def test_add_photos_to_post(db_session: AsyncSession) -> None:
    created = await posts.create_post(
        db_session, PostCreate(title="Photo Post", post_date="2026-01-01")
    )
    photo_id = await _make_photo(db_session, "2" * 64)

    updated = await posts.add_photos_to_post(db_session, created.id, [photo_id])
    assert len(updated.photos) == 1

    # adding the same photo again is a no-op, not a duplicate row
    updated_again = await posts.add_photos_to_post(db_session, created.id, [photo_id])
    assert len(updated_again.photos) == 1
