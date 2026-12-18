from datetime import date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.models import Photo, PhotoTag, Post, PostTag, Tag
from core.schemas import PhotoRead, PostSearchResult
from core.services.photos import enrich_photo


async def search_posts(
    session: AsyncSession,
    *,
    query: str | None = None,
    tags: list[str] | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[PostSearchResult]:
    stmt = select(Post).options(selectinload(Post.post_tags).selectinload(PostTag.tag))

    snippet_col = func.left(Post.title, 200)
    if query:
        tsquery = func.plainto_tsquery("english", query)
        stmt = stmt.where(Post.search_vector.op("@@")(tsquery))
        snippet_col = func.ts_headline("english", Post.title, tsquery)

    if tags:
        stmt = stmt.where(
            Post.id.in_(
                select(PostTag.post_id)
                .join(Tag, Tag.id == PostTag.tag_id)
                .where(Tag.name.in_(tags))
            )
        )
    if date_from is not None:
        stmt = stmt.where(Post.post_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(Post.post_date <= date_to)

    stmt = stmt.add_columns(snippet_col.label("snippet")).order_by(Post.post_date.desc())

    rows = (await session.execute(stmt)).all()
    return [
        PostSearchResult(
            id=post.id,
            title=post.title,
            post_date=post.post_date,
            snippet=snippet,
            tags=[pt.tag.name for pt in post.post_tags],
        )
        for post, snippet in rows
    ]


async def search_photos(
    session: AsyncSession,
    *,
    query: str | None = None,
    tags: list[str] | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[PhotoRead]:
    """Photos have no FTS `search_vector` of their own (§7 defines FTS for posts
    only) — this is a simpler ILIKE match across camera metadata plus tag names
    (so a free-text search for "sunset" finds photos tagged "sunset" even when
    nothing in the camera metadata mentions it), good enough for both
    'find the photo I shot with the 35mm' and 'find my sunset photos' queries."""
    stmt = select(Photo)
    if query:
        pattern = f"%{query}%"
        stmt = stmt.where(
            or_(
                Photo.camera_make.ilike(pattern),
                Photo.camera_model.ilike(pattern),
                Photo.lens.ilike(pattern),
                Photo.source_ref.ilike(pattern),
                Photo.id.in_(
                    select(PhotoTag.photo_id)
                    .join(Tag, Tag.id == PhotoTag.tag_id)
                    .where(Tag.name.ilike(pattern))
                ),
            )
        )
    if tags:
        stmt = stmt.where(
            Photo.id.in_(
                select(PhotoTag.photo_id)
                .join(Tag, Tag.id == PhotoTag.tag_id)
                .where(Tag.name.in_(tags))
            )
        )
    if date_from is not None:
        stmt = stmt.where(Photo.taken_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to is not None:
        stmt = stmt.where(Photo.taken_at <= datetime.combine(date_to, datetime.max.time()))

    stmt = stmt.order_by(Photo.imported_at.desc())
    photos = (await session.scalars(stmt)).all()
    return [await enrich_photo(session, p) for p in photos]
