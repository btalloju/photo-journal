import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import PostSection, SectionTemplate, SourceType
from core.schemas import PhotoCreate, PhotoUpdate, PostCreate, SectionTemplateCreate
from core.services import photos, posts, section_templates
from scripts.migrate_critique_to_photos import apply_plan, build_plan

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


async def _ai_notes_template(session: AsyncSession) -> SectionTemplate:
    """Unlike my_notes/tips_to_improve, ai_notes isn't seeded by the initial
    migration — created ad hoc via create_section_template in real usage.
    section_templates isn't truncated between tests (shared across the whole
    run), so check before creating rather than risk a duplicate-key error."""
    template = await session.scalar(
        select(SectionTemplate).where(SectionTemplate.key == "ai_notes")
    )
    if template is not None:
        return template
    created = await section_templates.create_section_template(
        session, SectionTemplateCreate(key="ai_notes", label="AI Notes", position=2)
    )
    result = await session.get(SectionTemplate, created.id)
    assert result is not None
    return result


async def test_migration_backfills_photo_and_shrinks_section(db_session: AsyncSession) -> None:
    photo_id = await _make_photo(db_session, "m1" + "0" * 62)
    photo = await photos.get_photo(db_session, photo_id)
    created = await posts.create_post(
        db_session, PostCreate(title="Migration Post", post_date="2026-01-01")
    )
    await posts.add_photos_to_post(db_session, created.id, [photo_id])

    # Bypass the guardrail deliberately, writing directly at the ORM level
    # rather than through update_post_section — simulates pre-existing
    # legacy data written before the guard existed.
    template = await _ai_notes_template(db_session)
    db_session.add(
        PostSection(
            post_id=created.id,
            section_template_id=template.id,
            content_markdown=(
                "Opening framing paragraph.\n\n"
                f"### {photo.short_code} — a nice shot\n\n"
                "This works because of the light.\n\n"
                "7/10 — solid.\n\n"
                "## Looking across these photos\n\n"
                "A pattern across the set."
            ),
        )
    )
    await db_session.commit()

    plans = await build_plan(db_session)
    plan = next(p for p in plans if p.post_id == str(created.id))
    assert len(plan.updates) == 1
    assert plan.updates[0].short_code == photo.short_code

    await apply_plan(db_session, plans)

    fetched_photo = await photos.get_photo(db_session, photo_id)
    assert fetched_photo.critique_title == "a nice shot"
    assert fetched_photo.critique_markdown == "This works because of the light.\n\n7/10 — solid."

    fetched_post = await posts.get_post(db_session, created.id)
    ai_notes = next(s for s in fetched_post.sections if s.section_template_id == template.id)
    assert ai_notes.content_markdown == (
        "Opening framing paragraph.\n\n## Looking across these photos\n\nA pattern across the set."
    )


async def test_migration_skips_photo_that_already_has_critique(db_session: AsyncSession) -> None:
    photo_id = await _make_photo(db_session, "m2" + "0" * 62)
    await photos.update_photo(
        db_session, photo_id, PhotoUpdate(critique_markdown="Already written.")
    )
    photo = await photos.get_photo(db_session, photo_id)
    created = await posts.create_post(
        db_session, PostCreate(title="Already Critiqued Post", post_date="2026-01-01")
    )
    await posts.add_photos_to_post(db_session, created.id, [photo_id])

    template = await _ai_notes_template(db_session)
    db_session.add(
        PostSection(
            post_id=created.id,
            section_template_id=template.id,
            content_markdown=f"### {photo.short_code} — old heading\n\nOld body text.",
        )
    )
    await db_session.commit()

    plans = await build_plan(db_session)
    plan = next(p for p in plans if p.post_id == str(created.id))
    assert plan.updates == []
    assert plan.skipped_already_critiqued == [photo.short_code]
    assert plan.new_ai_notes_content == f"### {photo.short_code} — old heading\n\nOld body text."


async def test_migration_attributes_multi_code_heading_to_the_attached_code(
    db_session: AsyncSession,
) -> None:
    """Real data: a multi-code heading like 'OHHM / 1CKW — ...' can have its
    FIRST code detached from the post (the near-duplicate that got pruned)
    while the SECOND is what's actually still attached. The migration must
    attribute the text to whichever code is attached, not blindly the
    first."""
    photo_id = await _make_photo(db_session, "m3" + "0" * 62)
    photo = await photos.get_photo(db_session, photo_id)
    created = await posts.create_post(
        db_session, PostCreate(title="Corridor Post", post_date="2026-01-01")
    )
    await posts.add_photos_to_post(db_session, created.id, [photo_id])

    template = await _ai_notes_template(db_session)
    db_session.add(
        PostSection(
            post_id=created.id,
            section_template_id=template.id,
            content_markdown=(
                f"### OHHM / {photo.short_code} — deeper into the corridor\n\n"
                "Body text about the corridor shot."
            ),
        )
    )
    await db_session.commit()

    plans = await build_plan(db_session)
    plan = next(p for p in plans if p.post_id == str(created.id))
    assert len(plan.updates) == 1
    assert plan.updates[0].short_code == photo.short_code
    assert plan.updates[0].critique_markdown == "Body text about the corridor shot."
    assert plan.new_ai_notes_content == ""

    await apply_plan(db_session, plans)
    fetched_photo = await photos.get_photo(db_session, photo_id)
    assert fetched_photo.critique_markdown == "Body text about the corridor shot."


async def test_migration_writes_to_both_codes_when_both_attached(
    db_session: AsyncSession,
) -> None:
    photo_id_1 = await _make_photo(db_session, "m4" + "0" * 62)
    photo_id_2 = await _make_photo(db_session, "m5" + "0" * 62)
    photo_1 = await photos.get_photo(db_session, photo_id_1)
    photo_2 = await photos.get_photo(db_session, photo_id_2)
    created = await posts.create_post(
        db_session, PostCreate(title="Archway Post", post_date="2026-01-01")
    )
    await posts.add_photos_to_post(db_session, created.id, [photo_id_1, photo_id_2])

    template = await _ai_notes_template(db_session)
    db_session.add(
        PostSection(
            post_id=created.id,
            section_template_id=template.id,
            content_markdown=(
                f"### {photo_1.short_code} / {photo_2.short_code} — the entrance archway\n\n"
                "Shared body text about the archway."
            ),
        )
    )
    await db_session.commit()

    plans = await build_plan(db_session)
    plan = next(p for p in plans if p.post_id == str(created.id))
    assert {u.short_code for u in plan.updates} == {photo_1.short_code, photo_2.short_code}
    assert all(u.critique_markdown == "Shared body text about the archway." for u in plan.updates)


async def test_migration_preserves_coded_heading_whose_photo_was_removed_from_post(
    db_session: AsyncSession,
) -> None:
    """Real data: a heading can reference a code that was never attached (or
    is no longer attached) to the post at all — the whole photo was removed.
    That text must stay in the section, not vanish."""
    created = await posts.create_post(
        db_session, PostCreate(title="Mural Post", post_date="2026-01-01")
    )

    template = await _ai_notes_template(db_session)
    db_session.add(
        PostSection(
            post_id=created.id,
            section_template_id=template.id,
            content_markdown=(
                "Opening paragraph.\n\n"
                "### G4Z5 / FCX9 — friends by the mural\n\n"
                "Body text about the mural shot."
            ),
        )
    )
    await db_session.commit()

    plans = await build_plan(db_session)
    plan = next(p for p in plans if p.post_id == str(created.id))
    assert plan.updates == []
    assert plan.skipped_not_attached == ["G4Z5", "FCX9"]
    assert plan.new_ai_notes_content == (
        "Opening paragraph.\n\n### G4Z5 / FCX9 — friends by the mural\n\n"
        "Body text about the mural shot."
    )


async def test_migration_preserves_wrapup_written_as_its_own_h3_heading(
    db_session: AsyncSession,
) -> None:
    photo_id = await _make_photo(db_session, "m6" + "0" * 62)
    photo = await photos.get_photo(db_session, photo_id)
    created = await posts.create_post(
        db_session, PostCreate(title="Market Post", post_date="2026-01-01")
    )
    await posts.add_photos_to_post(db_session, created.id, [photo_id])

    template = await _ai_notes_template(db_session)
    db_session.add(
        PostSection(
            post_id=created.id,
            section_template_id=template.id,
            content_markdown=(
                f"### {photo.short_code} — a nice shot\n\n"
                "This works because of the light.\n\n"
                "### Looking across this set\n\n"
                "A pattern worth naming across these shots."
            ),
        )
    )
    await db_session.commit()

    plans = await build_plan(db_session)
    plan = next(p for p in plans if p.post_id == str(created.id))
    assert len(plan.updates) == 1
    assert plan.updates[0].critique_markdown == "This works because of the light."
    assert plan.unparsed_headings == ["Looking across this set"]
    assert plan.new_ai_notes_content == (
        "### Looking across this set\n\nA pattern worth naming across these shots."
    )

    await apply_plan(db_session, plans)
    fetched_post = await posts.get_post(db_session, created.id)
    ai_notes = next(s for s in fetched_post.sections if s.section_template_id == template.id)
    assert ai_notes.content_markdown == (
        "### Looking across this set\n\nA pattern worth naming across these shots."
    )
