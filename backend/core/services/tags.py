import uuid
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.errors import DuplicateTagNameError, NotFoundError
from core.models import AddedBy, PhotoTag, Post, PostTag, Tag, TagKind
from core.schemas import TagCreate, TagRead
from core.services.photos import resolve_photo


async def resolve_tag(session: AsyncSession, tag_ref: str) -> Tag:
    """Resolve a tag by id or by name (case-insensitive, since Tag.name is
    CITEXT) — mirrors photos.py::resolve_photo's id-or-short_code pattern, so
    MCP tools and REST paths can accept whichever's more convenient."""
    tag: Tag | None = None
    try:
        tag_id = uuid.UUID(tag_ref)
    except ValueError:
        tag_id = None
    if tag_id is not None:
        tag = await session.get(Tag, tag_id)
    if tag is None:
        tag = await session.scalar(select(Tag).where(Tag.name == tag_ref))
    if tag is None:
        raise NotFoundError(f"No tag found for reference {tag_ref!r}")
    return tag


async def get_or_create_tag(
    session: AsyncSession, name: str, kind: TagKind = TagKind.custom
) -> Tag:
    tag = await session.scalar(select(Tag).where(Tag.name == name))
    if tag is not None:
        return tag
    tag = Tag(name=name, kind=kind)
    session.add(tag)
    await session.flush()
    return tag


async def create_tag(session: AsyncSession, data: TagCreate) -> TagRead:
    tag = await get_or_create_tag(session, data.name, data.kind)
    await session.commit()
    await session.refresh(tag)
    return TagRead.model_validate(tag)


async def list_tags(session: AsyncSession) -> list[TagRead]:
    tags = (await session.scalars(select(Tag).order_by(Tag.name))).all()
    return [TagRead.model_validate(t) for t in tags]


async def list_tag_names_for_photo(session: AsyncSession, photo_id: uuid.UUID) -> list[str]:
    names = (
        await session.scalars(
            select(Tag.name)
            .join(PhotoTag, PhotoTag.tag_id == Tag.id)
            .where(PhotoTag.photo_id == photo_id)
            .order_by(Tag.name)
        )
    ).all()
    return list(names)


async def add_tags(
    session: AsyncSession,
    target_type: Literal["photo", "post"],
    target_id: str,
    tag_names: list[str],
    added_by: AddedBy = AddedBy.user,
) -> list[TagRead]:
    result: list[Tag] = []
    if target_type == "photo":
        photo = await resolve_photo(session, target_id)
        for name in tag_names:
            tag = await get_or_create_tag(session, name)
            existing = await session.get(PhotoTag, (photo.id, tag.id))
            if existing is None:
                session.add(PhotoTag(photo_id=photo.id, tag_id=tag.id, added_by=added_by))
            result.append(tag)
    else:
        post_id = uuid.UUID(target_id)
        post = await session.get(Post, post_id)
        if post is None:
            raise NotFoundError(f"No post found with id {target_id!r}")
        for name in tag_names:
            tag = await get_or_create_tag(session, name)
            existing_post_tag = await session.get(PostTag, (post.id, tag.id))
            if existing_post_tag is None:
                session.add(PostTag(post_id=post.id, tag_id=tag.id))
            result.append(tag)
    await session.commit()
    return [TagRead.model_validate(t) for t in result]


async def remove_tags(
    session: AsyncSession,
    target_type: Literal["photo", "post"],
    target_id: str,
    tag_names: list[str],
) -> None:
    """Unlinks tags from one photo/post — the Tag row itself (and any other
    photo/post it's attached to) is untouched; use delete_tag to remove a tag
    everywhere. Idempotent: a tag name that isn't actually attached is
    silently skipped rather than raising, matching add_tags' add-if-missing
    style rather than erroring on already-correct state."""
    if target_type == "photo":
        photo = await resolve_photo(session, target_id)
        for name in tag_names:
            tag = await session.scalar(select(Tag).where(Tag.name == name))
            if tag is None:
                continue
            existing = await session.get(PhotoTag, (photo.id, tag.id))
            if existing is not None:
                await session.delete(existing)
    else:
        post_id = uuid.UUID(target_id)
        post = await session.get(Post, post_id)
        if post is None:
            raise NotFoundError(f"No post found with id {target_id!r}")
        for name in tag_names:
            tag = await session.scalar(select(Tag).where(Tag.name == name))
            if tag is None:
                continue
            existing_post_tag = await session.get(PostTag, (post.id, tag.id))
            if existing_post_tag is not None:
                await session.delete(existing_post_tag)
    await session.commit()


async def delete_tag(session: AsyncSession, tag_ref: str) -> None:
    """Deletes a tag entirely — every photo/post tagged with it loses the tag
    (photo_tags/post_tags rows cascade at the DB level, see models.py's
    ondelete="CASCADE"). Irreversible; unlike delete_photo/delete_post this
    isn't withheld from MCP, since removing a mistaken tag is low-stakes
    compared to losing a photo or a whole post."""
    tag = await resolve_tag(session, tag_ref)
    await session.delete(tag)
    await session.commit()


async def rename_tag(session: AsyncSession, tag_ref: str, new_name: str) -> TagRead:
    tag = await resolve_tag(session, tag_ref)
    existing = await session.scalar(select(Tag).where(Tag.name == new_name, Tag.id != tag.id))
    if existing is not None:
        raise DuplicateTagNameError(f"A tag named {new_name!r} already exists")
    tag.name = new_name
    await session.commit()
    await session.refresh(tag)
    return TagRead.model_validate(tag)
