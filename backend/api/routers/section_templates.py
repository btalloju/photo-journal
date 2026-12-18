import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session
from core.schemas import SectionTemplateCreate, SectionTemplateRead, SectionTemplateUpdate
from core.services import section_templates

router = APIRouter(prefix="/section-templates", tags=["section-templates"])


@router.get("")
async def list_section_templates(
    session: AsyncSession = Depends(get_session),
) -> list[SectionTemplateRead]:
    return await section_templates.list_section_templates(session)


@router.post("", status_code=201)
async def create_section_template(
    data: SectionTemplateCreate, session: AsyncSession = Depends(get_session)
) -> SectionTemplateRead:
    return await section_templates.create_section_template(session, data)


@router.patch("/{template_id}")
async def update_section_template(
    template_id: uuid.UUID,
    data: SectionTemplateUpdate,
    session: AsyncSession = Depends(get_session),
) -> SectionTemplateRead:
    return await section_templates.update_section_template(session, template_id, data)
