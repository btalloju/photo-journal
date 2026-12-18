import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.errors import NotFoundError
from core.models import SectionTemplate
from core.schemas import SectionTemplateCreate, SectionTemplateRead, SectionTemplateUpdate


async def list_section_templates(session: AsyncSession) -> list[SectionTemplateRead]:
    templates = (
        await session.scalars(select(SectionTemplate).order_by(SectionTemplate.position))
    ).all()
    return [SectionTemplateRead.model_validate(t) for t in templates]


async def create_section_template(
    session: AsyncSession, data: SectionTemplateCreate
) -> SectionTemplateRead:
    template = SectionTemplate(**data.model_dump())
    session.add(template)
    await session.commit()
    await session.refresh(template)
    return SectionTemplateRead.model_validate(template)


async def update_section_template(
    session: AsyncSession, template_id: uuid.UUID, data: SectionTemplateUpdate
) -> SectionTemplateRead:
    template = await session.get(SectionTemplate, template_id)
    if template is None:
        raise NotFoundError(f"No section template found with id {template_id}")
    if data.label is not None:
        template.label = data.label
    if data.position is not None:
        template.position = data.position
    await session.commit()
    await session.refresh(template)
    return SectionTemplateRead.model_validate(template)
