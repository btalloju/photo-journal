import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from core.errors import NotFoundError
from core.schemas import SectionTemplateCreate, SectionTemplateUpdate
from core.services import section_templates

pytestmark = pytest.mark.asyncio


async def test_list_section_templates_includes_seeded_defaults(
    db_session: AsyncSession,
) -> None:
    templates = await section_templates.list_section_templates(db_session)
    keys = {t.key for t in templates}
    assert {"my_notes", "tips_to_improve"}.issubset(keys)


async def test_create_and_update_section_template(db_session: AsyncSession) -> None:
    created = await section_templates.create_section_template(
        db_session, SectionTemplateCreate(key="gear_used", label="Gear Used", position=5)
    )
    assert created.label == "Gear Used"

    updated = await section_templates.update_section_template(
        db_session, created.id, SectionTemplateUpdate(label="Equipment")
    )
    assert updated.label == "Equipment"
    assert updated.position == 5


async def test_update_section_template_not_found(db_session: AsyncSession) -> None:
    import uuid

    with pytest.raises(NotFoundError):
        await section_templates.update_section_template(
            db_session, uuid.uuid4(), SectionTemplateUpdate(label="X")
        )
