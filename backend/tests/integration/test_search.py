from datetime import date

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import SourceType
from core.schemas import PhotoCreate, PostCreate
from core.services import photos, posts, search
from core.services import tags as tags_service

pytestmark = pytest.mark.asyncio


async def test_search_vector_trigger_covers_title_sections_and_tags(
    db_session: AsyncSession,
) -> None:
    """Proves the search_vector trigger (migration 88d415765aee) actually populates
    from all three sources it's supposed to span, not just plain CRUD."""
    await posts.create_post(
        db_session,
        PostCreate(
            title="Golden Hour",
            post_date="2026-01-01",
            sections={"my_notes": "Beautiful backlit portrait with warm rim light."},
            tags=["silhouette"],
        ),
    )

    by_title = await search.search_posts(db_session, query="golden")
    assert len(by_title) == 1

    by_section_content = await search.search_posts(db_session, query="backlit")
    assert len(by_section_content) == 1

    by_tag_text = await search.search_posts(db_session, query="silhouette")
    assert len(by_tag_text) == 1

    no_match = await search.search_posts(db_session, query="nonexistentword")
    assert no_match == []


async def test_search_posts_filters_by_tag_and_date(db_session: AsyncSession) -> None:
    await posts.create_post(
        db_session,
        PostCreate(title="Winter Walk", post_date="2026-01-15", tags=["snow"]),
    )
    await posts.create_post(
        db_session,
        PostCreate(title="Summer Swim", post_date="2026-07-15", tags=["ocean"]),
    )

    winter_only = await search.search_posts(db_session, tags=["snow"])
    assert [p.title for p in winter_only] == ["Winter Walk"]

    date_filtered = await search.search_posts(
        db_session, date_from=date(2026, 6, 1), date_to=date(2026, 12, 31)
    )
    assert [p.title for p in date_filtered] == ["Summer Swim"]


async def test_search_photos_query_matches_tag_name(db_session: AsyncSession) -> None:
    """search_photos's free-text `query` previously only matched camera
    metadata (make/model/lens/source_ref) — a photo tagged 'sunset' with no
    camera info mentioning it wouldn't turn up for a 'sunset' search, which is
    exactly the case a real search box needs to handle."""
    photo = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/tagged.jpg",
            checksum_sha256="e" * 64,
            mime_type="image/jpeg",
            width=10,
            height=10,
        ),
    )
    other = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/untagged.jpg",
            checksum_sha256="f" * 64,
            mime_type="image/jpeg",
            width=10,
            height=10,
        ),
    )
    await tags_service.add_tags(db_session, "photo", str(photo.id), ["sunset"])

    results = await search.search_photos(db_session, query="sunset")
    assert [p.id for p in results] == [photo.id]
    assert other.id not in [p.id for p in results]
