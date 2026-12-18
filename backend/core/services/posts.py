import re
import uuid
from typing import Literal

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.errors import EmbeddedPhotoCritiqueError, NotFoundError
from core.models import Photo, Post, PostPhoto, PostSection, PostTag, SectionTemplate
from core.schemas import PostCreate, PostDetailRead, PostRead, PostSectionRead, PostUpdate
from core.services.photos import enrich_photo, resolve_photo
from core.services.tags import get_or_create_tag

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_HEADING_CODE_RE = re.compile(r"^###\s+([A-Z0-9]{4})\b", re.MULTILINE)


def _slugify(title: str) -> str:
    slug = _SLUG_RE.sub("-", title.lower()).strip("-")
    return slug or "post"


async def _unique_slug(session: AsyncSession, title: str) -> str:
    base = _slugify(title)
    slug = base
    suffix = 2
    while await session.scalar(select(Post.id).where(Post.slug == slug)) is not None:
        slug = f"{base}-{suffix}"
        suffix += 1
    return slug


def _reject_embedded_photo_critique(content_markdown: str, attached_short_codes: set[str]) -> None:
    """A photo's write-up belongs on the photo (critique_photo), never
    embedded in a post section — see the design spec
    docs/superpowers/specs/2026-08-02-critique-single-source-of-truth-design.md.
    Only rejects headings whose code matches one of *this post's own*
    attached photos; a heading that happens to look like a code but isn't
    one of this post's photos (or isn't a code at all) is left alone."""
    for match in _HEADING_CODE_RE.finditer(content_markdown):
        code = match.group(1)
        if code in attached_short_codes:
            raise EmbeddedPhotoCritiqueError(
                f"Photo write-ups now live on the photo — call "
                f"critique_photo({code!r}, ...) instead of writing "
                f"'### {code}' into a post section."
            )


def _post_detail_query() -> Select[tuple[Post]]:
    return select(Post).options(
        selectinload(Post.sections),
        selectinload(Post.post_photos).selectinload(PostPhoto.photo),
        selectinload(Post.post_tags).selectinload(PostTag.tag),
    )


async def _to_detail(session: AsyncSession, post: Post) -> PostDetailRead:
    # Nested photos need core.services.photos.enrich_photo, not a plain
    # PhotoRead.model_validate(pp.photo) — tags/posts/original_local_path
    # (used by the Lightbox's tag chips and "Copy file path" control) come
    # from separate joins/settings, not direct ORM attributes, so without
    # this they silently stayed at PhotoRead's empty/None defaults whenever
    # photos were viewed via a post (PostEditor's Lightbox) rather than the
    # Library grid (which does go through list_photos -> enrich_photo).
    photos = [await enrich_photo(session, pp.photo) for pp in post.post_photos]
    return PostDetailRead(
        id=post.id,
        title=post.title,
        slug=post.slug,
        post_date=post.post_date,
        status=post.status,
        created_at=post.created_at,
        updated_at=post.updated_at,
        sections=[PostSectionRead.model_validate(s) for s in post.sections],
        photos=photos,
        tags=[pt.tag for pt in post.post_tags],
    )


async def get_post_orm(session: AsyncSession, post_id: uuid.UUID) -> Post:
    post = await session.scalar(_post_detail_query().where(Post.id == post_id))
    if post is None:
        raise NotFoundError(f"No post found with id {post_id}")
    return post


async def get_post(session: AsyncSession, post_id: uuid.UUID) -> PostDetailRead:
    post = await get_post_orm(session, post_id)
    return await _to_detail(session, post)


async def list_posts(session: AsyncSession) -> list[PostRead]:
    posts = (await session.scalars(select(Post).order_by(Post.post_date.desc()))).all()
    return [PostRead.model_validate(p) for p in posts]


async def create_post(session: AsyncSession, data: PostCreate) -> PostDetailRead:
    slug = await _unique_slug(session, data.title)
    post = Post(title=data.title, slug=slug, post_date=data.post_date)
    session.add(post)
    await session.flush()

    attached_codes: set[str] = set()
    for position, photo_ref in enumerate(data.photo_ids):
        photo = await resolve_photo(session, photo_ref)
        session.add(PostPhoto(post_id=post.id, photo_id=photo.id, position=position))
        attached_codes.add(photo.short_code)

    for section_key, content_markdown in data.sections.items():
        template = await session.scalar(
            select(SectionTemplate).where(SectionTemplate.key == section_key)
        )
        if template is None:
            raise NotFoundError(f"No section template found with key {section_key!r}")
        _reject_embedded_photo_critique(content_markdown, attached_codes)
        session.add(
            PostSection(
                post_id=post.id,
                section_template_id=template.id,
                content_markdown=content_markdown,
            )
        )

    for tag_name in data.tags:
        tag = await get_or_create_tag(session, tag_name)
        session.add(PostTag(post_id=post.id, tag_id=tag.id))

    await session.commit()
    return await get_post(session, post.id)


async def update_post(
    session: AsyncSession, post_id: uuid.UUID, data: PostUpdate
) -> PostDetailRead:
    post = await session.get(Post, post_id)
    if post is None:
        raise NotFoundError(f"No post found with id {post_id}")
    if data.title is not None:
        post.title = data.title
    if data.post_date is not None:
        post.post_date = data.post_date
    if data.status is not None:
        post.status = data.status
    await session.commit()
    return await get_post(session, post_id)


async def update_post_section(
    session: AsyncSession,
    post_id: uuid.UUID,
    section_key: str,
    content_markdown: str,
    mode: Literal["replace", "append"] = "replace",
) -> PostSectionRead:
    template = await session.scalar(
        select(SectionTemplate).where(SectionTemplate.key == section_key)
    )
    if template is None:
        raise NotFoundError(f"No section template found with key {section_key!r}")

    attached_codes = set(
        (
            await session.scalars(
                select(Photo.short_code)
                .join(PostPhoto, PostPhoto.photo_id == Photo.id)
                .where(PostPhoto.post_id == post_id)
            )
        ).all()
    )
    _reject_embedded_photo_critique(content_markdown, attached_codes)

    section = await session.scalar(
        select(PostSection).where(
            PostSection.post_id == post_id, PostSection.section_template_id == template.id
        )
    )
    if section is None:
        section = PostSection(post_id=post_id, section_template_id=template.id, content_markdown="")
        session.add(section)

    if mode == "append" and section.content_markdown:
        section.content_markdown = f"{section.content_markdown}\n\n{content_markdown}"
    else:
        section.content_markdown = content_markdown

    await session.commit()
    await session.refresh(section)
    return PostSectionRead.model_validate(section)


async def add_photos_to_post(
    session: AsyncSession, post_id: uuid.UUID, photo_refs: list[str]
) -> PostDetailRead:
    post = await session.get(Post, post_id)
    if post is None:
        raise NotFoundError(f"No post found with id {post_id}")

    current_max = await session.scalar(
        select(PostPhoto.position)
        .where(PostPhoto.post_id == post_id)
        .order_by(PostPhoto.position.desc())
        .limit(1)
    )
    next_position = (current_max or 0) + 1

    for offset, photo_ref in enumerate(photo_refs):
        photo = await resolve_photo(session, photo_ref)
        existing = await session.get(PostPhoto, (post_id, photo.id))
        if existing is None:
            session.add(
                PostPhoto(post_id=post_id, photo_id=photo.id, position=next_position + offset)
            )

    await session.commit()
    return await get_post(session, post_id)


async def remove_photo_from_post(
    session: AsyncSession, post_id: uuid.UUID, photo_id: uuid.UUID
) -> PostDetailRead:
    post_photo = await session.get(PostPhoto, (post_id, photo_id))
    if post_photo is None:
        raise NotFoundError(f"Photo {photo_id} is not attached to post {post_id}")
    await session.delete(post_photo)
    await session.commit()
    return await get_post(session, post_id)


async def delete_post(session: AsyncSession, post_id: uuid.UUID) -> None:
    post = await session.get(Post, post_id)
    if post is None:
        raise NotFoundError(f"No post found with id {post_id}")
    await session.delete(post)
    await session.commit()
