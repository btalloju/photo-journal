"""One-time backfill: extract per-photo critique text embedded in each post's
ai_notes section (the '### CODE — description' convention, see AGENTS.md's
former "How to write the critique" section) into
Photo.critique_markdown/critique_title, and shrink each post's ai_notes
section down to just the text that was actually migrated away from. See the
design spec at
docs/superpowers/specs/2026-08-02-critique-single-source-of-truth-design.md
for the full rationale.

Losslessness invariant: new_ai_notes_content is the original content with
exactly the migrated '### ' blocks removed. Every '### ' block that is NOT
migrated (no code, code not attached to this post, or the attached photo
already has a critique) is kept verbatim in the section, in its original
position — nothing is ever silently dropped.

Dry-run by default (prints a report, writes nothing). Pass --apply to
actually write the changes. Idempotent: a photo that already has
critique_markdown set is skipped (its block is preserved in the section,
not overwritten).

Usage (from backend/):
    uv run python scripts/migrate_critique_to_photos.py            # dry run
    uv run python scripts/migrate_critique_to_photos.py --apply    # apply
"""

import argparse
import asyncio
import re
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402
from sqlalchemy.orm import selectinload  # noqa: E402

from core.db import get_session_factory  # noqa: E402
from core.models import Photo, Post, PostPhoto, PostSection, SectionTemplate  # noqa: E402

_HEADING_SPLIT_RE = re.compile(r"(?m)^### ")
_CODE_RE = re.compile(r"\b([A-Z0-9]{4})\b")
_BATCH_DIVIDER_RE = re.compile(r"^##\s+Batch\s+\d+\s*\n?", re.MULTILINE | re.IGNORECASE)
_H2_RE = re.compile(r"^##\s", re.MULTILINE)


def _extract_codes(heading_line: str) -> list[str]:
    """All 4-char codes mentioned in a heading, in order (e.g. 'LM4E / 69PA
    — the convex mirror' -> ['LM4E', '69PA']). A heading may reference more
    than one photo when it originally covered a near-duplicate cluster;
    which of those codes is still attached to the post (and therefore the
    real target of this text) is only known by the caller, since attachment
    is a post-level fact the heading text itself can't say."""
    return _CODE_RE.findall(heading_line)


def _heading_title(heading_line: str) -> str | None:
    _, _, rest = heading_line.partition("—")
    return rest.strip() or None


@dataclass
class Segment:
    """One '### ...' block from an ai_notes section, not yet resolved
    against the post's attached photos."""

    heading_line: str
    body: str
    codes: list[str]
    critique_title: str | None

    def reconstruct(self) -> str:
        heading = f"### {self.heading_line}"
        return f"{heading}\n\n{self.body}" if self.body else heading


@dataclass
class ParsedAiNotes:
    intro: str
    segments: list[Segment]
    trailing_wrapup: str


def _parse_ai_notes(content: str) -> ParsedAiNotes:
    """Batch dividers ('## Batch N') are stripped first since they're a pure
    writing-process artifact (see AGENTS.md's old batched-critique
    workflow) — real content never intentionally contains them. After
    stripping, the only remaining '## ' line (if any) is the true wrap-up
    prose, and it can only appear inside the last '### ' block's body (a
    wrap-up written as its own '### ' heading, e.g. '### Looking across
    this set', is handled uniformly as a codeless Segment — see
    Segment.codes — so its text is preserved rather than discarded)."""
    content = _BATCH_DIVIDER_RE.sub("", content)
    pieces = _HEADING_SPLIT_RE.split(content)
    intro = pieces[0].strip()

    segments: list[Segment] = []
    trailing_wrapup = ""
    photo_chunks = pieces[1:]
    for i, chunk in enumerate(photo_chunks):
        heading_line, _, body = chunk.partition("\n")
        heading_line = heading_line.strip()

        is_last = i == len(photo_chunks) - 1
        if is_last:
            wrapup_match = _H2_RE.search(body)
            if wrapup_match:
                trailing_wrapup = body[wrapup_match.start() :].strip()
                body = body[: wrapup_match.start()]

        segments.append(
            Segment(
                heading_line=heading_line,
                body=body.strip(),
                codes=_extract_codes(heading_line),
                critique_title=_heading_title(heading_line),
            )
        )

    return ParsedAiNotes(intro=intro, segments=segments, trailing_wrapup=trailing_wrapup)


@dataclass
class PhotoUpdatePlan:
    photo_id: str
    short_code: str
    critique_title: str | None
    critique_markdown: str


@dataclass
class PostPlan:
    post_id: str
    post_title: str
    section_id: str
    new_ai_notes_content: str
    updates: list[PhotoUpdatePlan] = field(default_factory=list)
    skipped_not_attached: list[str] = field(default_factory=list)
    skipped_already_critiqued: list[str] = field(default_factory=list)
    unparsed_headings: list[str] = field(default_factory=list)


async def build_plan(session: AsyncSession) -> list[PostPlan]:
    ai_notes_template = await session.scalar(
        select(SectionTemplate).where(SectionTemplate.key == "ai_notes")
    )
    if ai_notes_template is None:
        return []

    posts_stmt = (
        select(Post)
        .join(PostSection, PostSection.post_id == Post.id)
        .where(PostSection.section_template_id == ai_notes_template.id)
        .options(
            selectinload(Post.sections),
            selectinload(Post.post_photos).selectinload(PostPhoto.photo),
        )
    )
    all_posts = (await session.scalars(posts_stmt)).unique().all()

    plans: list[PostPlan] = []
    for post in all_posts:
        section = next(
            (s for s in post.sections if s.section_template_id == ai_notes_template.id), None
        )
        if section is None or not section.content_markdown:
            continue

        parsed = _parse_ai_notes(section.content_markdown)
        attached_by_code = {pp.photo.short_code: pp.photo for pp in post.post_photos}

        plan = PostPlan(
            post_id=str(post.id),
            post_title=post.title,
            section_id=str(section.id),
            new_ai_notes_content="",
        )

        kept_pieces: list[str] = [parsed.intro] if parsed.intro else []

        for segment in parsed.segments:
            attached_codes = [c for c in segment.codes if c in attached_by_code]
            migratable_codes = [
                c for c in attached_codes if attached_by_code[c].critique_markdown is None
            ]
            already_critiqued_codes = [
                c for c in attached_codes if attached_by_code[c].critique_markdown is not None
            ]

            if migratable_codes:
                for code in migratable_codes:
                    photo = attached_by_code[code]
                    plan.updates.append(
                        PhotoUpdatePlan(
                            photo_id=str(photo.id),
                            short_code=code,
                            critique_title=segment.critique_title,
                            critique_markdown=segment.body,
                        )
                    )
                plan.skipped_already_critiqued.extend(already_critiqued_codes)
                # Migrated: this segment's text now lives on the photo(s)
                # above, so it's removed from the section rather than kept.
                continue

            # Nothing migratable — preserve the segment verbatim so its text
            # is never lost, and report why for the dry-run.
            kept_pieces.append(segment.reconstruct())
            if already_critiqued_codes:
                plan.skipped_already_critiqued.extend(already_critiqued_codes)
            elif segment.codes:
                plan.skipped_not_attached.extend(segment.codes)
            else:
                plan.unparsed_headings.append(segment.heading_line)

        if parsed.trailing_wrapup:
            kept_pieces.append(parsed.trailing_wrapup)

        plan.new_ai_notes_content = "\n\n".join(p for p in kept_pieces if p)
        plans.append(plan)

    return plans


async def apply_plan(session: AsyncSession, plans: list[PostPlan]) -> None:
    for plan in plans:
        for update in plan.updates:
            photo = await session.get(Photo, uuid.UUID(update.photo_id))
            assert photo is not None
            photo.critique_markdown = update.critique_markdown
            photo.critique_title = update.critique_title

        section = await session.get(PostSection, uuid.UUID(plan.section_id))
        assert section is not None
        section.content_markdown = plan.new_ai_notes_content

    await session.commit()


def print_report(plans: list[PostPlan]) -> None:
    total_updates = sum(len(p.updates) for p in plans)
    total_skipped_attached = sum(len(p.skipped_not_attached) for p in plans)
    total_skipped_already = sum(len(p.skipped_already_critiqued) for p in plans)
    total_unparsed = sum(len(p.unparsed_headings) for p in plans)

    print(f"{len(plans)} posts scanned")
    print(f"{total_updates} photos would be updated")
    if total_skipped_already:
        print(f"{total_skipped_already} headings skipped (photo already has critique_markdown,")
        print("  text preserved in section):")
        for plan in plans:
            for code in plan.skipped_already_critiqued:
                print(f"  - {plan.post_title!r} ({plan.post_id}): {code}")
    if total_skipped_attached:
        print(f"{total_skipped_attached} headings skipped (short_code not attached to this")
        print("  post, text preserved in section):")
        for plan in plans:
            for code in plan.skipped_not_attached:
                print(f"  - {plan.post_title!r} ({plan.post_id}): {code}")
    if total_unparsed:
        print(f"{total_unparsed} headings skipped (no parseable short_code, text preserved")
        print("  in section):")
        for plan in plans:
            for heading in plan.unparsed_headings:
                print(f"  - {plan.post_title!r} ({plan.post_id}): {heading!r}")

    print()
    print("Per-post section size accounting (nothing should look drastically off):")
    for plan in plans:
        migrated_chars = sum(len(u.critique_markdown) for u in plan.updates)
        preserved_chars = len(plan.new_ai_notes_content)
        n_kept = (
            len(plan.skipped_not_attached)
            + len(plan.skipped_already_critiqued)
            + len(plan.unparsed_headings)
        )
        print(
            f"  - {plan.post_title!r}: {len(plan.updates)} migrated "
            f"({migrated_chars} chars), {n_kept} block(s) preserved "
            f"({preserved_chars} chars remaining in section)"
        )


async def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write the changes (default: dry run)")
    args = parser.parse_args()

    session_factory = get_session_factory()
    async with session_factory() as session:
        plans = await build_plan(session)
        print_report(plans)
        if args.apply:
            await apply_plan(session, plans)
            print("Applied.")
        else:
            print("Dry run only — pass --apply to write these changes.")


if __name__ == "__main__":
    asyncio.run(_main())
