import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session
from core.schemas import AddTagsRequest, RenameTagRequest, TagCreate, TagRead
from core.services import tags

router = APIRouter(tags=["tags"])


@router.get("/tags")
async def list_tags(session: AsyncSession = Depends(get_session)) -> list[TagRead]:
    return await tags.list_tags(session)


@router.post("/tags", status_code=201)
async def create_tag(data: TagCreate, session: AsyncSession = Depends(get_session)) -> TagRead:
    return await tags.create_tag(session, data)


@router.patch("/tags/{tag_ref}")
async def rename_tag(
    tag_ref: str, data: RenameTagRequest, session: AsyncSession = Depends(get_session)
) -> TagRead:
    return await tags.rename_tag(session, tag_ref, data.name)


@router.delete("/tags/{tag_ref}", status_code=204)
async def delete_tag(tag_ref: str, session: AsyncSession = Depends(get_session)) -> None:
    """Deletes the tag entirely — every photo/post tagged with it loses the
    tag. To remove a tag from just one photo/post, use the nested
    DELETE .../tags/{tag_name} routes below instead."""
    await tags.delete_tag(session, tag_ref)


@router.post("/posts/{post_id}/tags")
async def add_tags_to_post(
    post_id: uuid.UUID, data: AddTagsRequest, session: AsyncSession = Depends(get_session)
) -> list[TagRead]:
    return await tags.add_tags(session, "post", str(post_id), data.tags)


@router.delete("/posts/{post_id}/tags/{tag_name}", status_code=204)
async def remove_tag_from_post(
    post_id: uuid.UUID, tag_name: str, session: AsyncSession = Depends(get_session)
) -> None:
    await tags.remove_tags(session, "post", str(post_id), [tag_name])


@router.post("/photos/{photo_ref}/tags")
async def add_tags_to_photo(
    photo_ref: str, data: AddTagsRequest, session: AsyncSession = Depends(get_session)
) -> list[TagRead]:
    return await tags.add_tags(session, "photo", photo_ref, data.tags)


@router.delete("/photos/{photo_ref}/tags/{tag_name}", status_code=204)
async def remove_tag_from_photo(
    photo_ref: str, tag_name: str, session: AsyncSession = Depends(get_session)
) -> None:
    await tags.remove_tags(session, "photo", photo_ref, [tag_name])
