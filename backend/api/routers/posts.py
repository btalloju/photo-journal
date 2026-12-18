import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session
from core.schemas import (
    AddPhotosToPostRequest,
    PostCreate,
    PostDetailRead,
    PostRead,
    PostSectionRead,
    PostUpdate,
    UpdateSectionRequest,
)
from core.services import posts

router = APIRouter(prefix="/posts", tags=["posts"])


@router.get("")
async def list_posts(session: AsyncSession = Depends(get_session)) -> list[PostRead]:
    return await posts.list_posts(session)


@router.post("", status_code=201)
async def create_post(
    data: PostCreate, session: AsyncSession = Depends(get_session)
) -> PostDetailRead:
    return await posts.create_post(session, data)


@router.get("/{post_id}")
async def get_post(
    post_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> PostDetailRead:
    return await posts.get_post(session, post_id)


@router.patch("/{post_id}")
async def update_post(
    post_id: uuid.UUID, data: PostUpdate, session: AsyncSession = Depends(get_session)
) -> PostDetailRead:
    return await posts.update_post(session, post_id, data)


@router.delete("/{post_id}", status_code=204)
async def delete_post(post_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> None:
    await posts.delete_post(session, post_id)


@router.put("/{post_id}/sections/{section_key}")
async def update_post_section(
    post_id: uuid.UUID,
    section_key: str,
    data: UpdateSectionRequest,
    session: AsyncSession = Depends(get_session),
) -> PostSectionRead:
    return await posts.update_post_section(
        session, post_id, section_key, data.content_markdown, data.mode
    )


@router.post("/{post_id}/photos")
async def add_photos_to_post(
    post_id: uuid.UUID,
    data: AddPhotosToPostRequest,
    session: AsyncSession = Depends(get_session),
) -> PostDetailRead:
    return await posts.add_photos_to_post(session, post_id, data.photo_ids)


@router.delete("/{post_id}/photos/{photo_id}")
async def remove_photo_from_post(
    post_id: uuid.UUID,
    photo_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> PostDetailRead:
    return await posts.remove_photo_from_post(session, post_id, photo_id)
