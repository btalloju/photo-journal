# Critique Single Source of Truth Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `Photo.critique_markdown` (+ new `Photo.critique_title`) the only place a photo's critique write-up lives — migrate the text already embedded in existing posts' `ai_notes` sections onto the photos themselves, shrink those sections down to just their post-level intro/wrap-up prose, and stop new per-photo critique from ever being written into a post section again.

**Architecture:** Add `Photo.critique_title`. Add a structural guardrail (`update_post_section`/`create_post` reject a `### <attached-photo-code>` heading, pointing the caller at `critique_photo`). Write a standalone, dry-run-first migration script that parses existing `ai_notes` content and backfills photos, shrinking each section to its remaining intro/wrap-up. On the frontend, replace the generic free-text `ai_notes` reading view with one that renders intro → each attached photo's own critique (read from `photos[]`, not the section blob) → wrap-up — no backend assembly needed, since `get_post` (REST and MCP) already returns full `PhotoRead` objects per attached photo.

**Tech Stack:** FastAPI + SQLAlchemy async + Alembic (backend), MCP Python SDK, React + TanStack Query + React Router + Tailwind v4 (frontend), pytest/testcontainers (backend tests), Vitest + RTL (frontend tests).

## Global Constraints

- Service-layer contract: every `core/services/*.py` function takes `AsyncSession` first, commits its own transaction, returns/accepts only `core/schemas.py` Pydantic models — never raw ORM objects (see `core/services/__init__.py`).
- REST routers and MCP tools must call the same shared service function — never duplicate business logic between them. The `update_post_section` guardrail therefore lives in `core/services/posts.py`, not duplicated in the router or the MCP tool.
- `Photo.critique_title`/`critique_markdown` follow the existing "validate at the Pydantic layer, no DB constraint" convention already used for `rating`.
- Short codes are always 4 characters, uppercase alphanumeric (`core/services/photos.py::_SHORT_CODE_ALPHABET = string.ascii_uppercase + string.digits`) — every regex in this plan matches `[A-Z0-9]{4}` exactly, matching the frontend's existing `MarkdownRenderer.tsx::SHORT_CODE_SPLIT_RE`.
- Frontend: `frontend/src/api/schema.d.ts` is generated (`uv run python scripts/dump_openapi.py` then `npm run generate:api` from `frontend/`) — never hand-edit it.
- Do not put a co-authored message in git commits (project convention, see `CLAUDE.md`).
- The migration script (Task 4) is deliberately **not** an Alembic migration — it's content-parsing logic applied once to real data, run manually with a dry-run report reviewed before `--apply`, per the design spec's explicit reasoning.

---

### Task 1: Add `critique_title` to the Photo model + migration

**Files:**
- Modify: `backend/core/models.py` (Photo class, after `critique_markdown`)
- Create: `backend/migrations/versions/e738662b939c_add_photo_critique_title.py`

**Interfaces:**
- Produces: `Photo.critique_title: str | None` column, nullable, `String(255)` — Task 2 exposes it through schemas; Task 4's migration script writes it.

- [ ] **Step 1: Add the column to the model**

In `backend/core/models.py`, the `Photo` class currently has:

```python
    # Freeform critique text for this photo, independent of any Post — lets a
    # photo be critiqued/rated/tagged without attaching it to a publication.
    # Settable by the MCP critique_photo tool or manually on the photo detail
    # page. Separate from Post section content (post_sections.content_markdown)
    # — this field never appears in a Post's AI Notes/My Notes.
    critique_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    short_code: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
```

Add `critique_title` between them:

```python
    # Freeform critique text for this photo, independent of any Post — lets a
    # photo be critiqued/rated/tagged without attaching it to a publication.
    # Settable by the MCP critique_photo tool or manually on the photo detail
    # page. Separate from Post section content (post_sections.content_markdown)
    # — this field never appears in a Post's AI Notes/My Notes.
    critique_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Short caption from the photo's critique heading (e.g. "cat statue, tight
    # portrait crop") — was folded into a post's "### CODE — description"
    # heading before critique moved to live on the photo directly (see
    # scripts/migrate_critique_to_photos.py). Settable via critique_photo or
    # manually on the photo detail page.
    critique_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    short_code: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
```

- [ ] **Step 2: Write the migration**

Create `backend/migrations/versions/e738662b939c_add_photo_critique_title.py`:

```python
"""add photo critique title

Revision ID: e738662b939c
Revises: a896cfa261d3
Create Date: 2026-08-02 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e738662b939c"
down_revision: str | Sequence[str] | None = "a896cfa261d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # See core/models.py::Photo.critique_title.
    op.add_column("photos", sa.Column("critique_title", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("photos", "critique_title")
```

- [ ] **Step 3: Verify the migration applies cleanly**

From `backend/`, with the dev DB running (`docker compose -f ../infra/docker/docker-compose.yml up -d db` if it isn't already):

Run: `uv run alembic upgrade head`
Expected: no errors, final log line shows `Running upgrade a896cfa261d3 -> e738662b939c, add photo critique title`.

Run: `uv run alembic downgrade -1 && uv run alembic upgrade head`
Expected: both commands succeed with no errors.

- [ ] **Step 4: Commit**

```bash
git add backend/core/models.py backend/migrations/versions/e738662b939c_add_photo_critique_title.py
git commit -m "Add critique_title column to Photo"
```

---

### Task 2: Expose `critique_title` through schemas and `critique_photo`

**Files:**
- Modify: `backend/core/schemas.py` (`PhotoRead`, `PhotoUpdate`)
- Modify: `backend/mcp_server/tools.py` (`critique_photo`, `_photo_summary`)
- Test: `backend/tests/integration/test_photos.py`
- Test: `backend/tests/integration/test_api.py`
- Test: `backend/tests/mcp/test_tools.py`

**Interfaces:**
- Consumes: `Photo.critique_title` (Task 1).
- Produces: `PhotoRead.critique_title: str | None = None`, `PhotoUpdate.critique_title: str | None = None`, MCP `critique_photo(photo_id_or_short_code, critique_markdown, critique_title=None)`. Task 4's migration script and Task 7's frontend both consume `critique_title` from `PhotoRead`.

- [ ] **Step 1: Write the failing service-level test**

In `backend/tests/integration/test_photos.py`, add after `test_update_photo_sets_critique`:

```python
async def test_update_photo_sets_critique_title(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(db_session, _photo_data(checksum_sha256="q" * 64))

    updated = await photos.update_photo(
        db_session, str(photo.id), PhotoUpdate(critique_title="cat statue, tight portrait crop")
    )
    assert updated.critique_title == "cat statue, tight portrait crop"

    fetched = await photos.get_photo(db_session, str(photo.id))
    assert fetched.critique_title == "cat statue, tight portrait crop"
```

- [ ] **Step 2: Run it to verify it fails**

From `backend/`:
Run: `uv run pytest tests/integration/test_photos.py::test_update_photo_sets_critique_title -v`
Expected: FAIL — `PhotoUpdate` has no field `critique_title`.

- [ ] **Step 3: Add the fields to the schemas**

In `backend/core/schemas.py`, `PhotoRead` currently has:

```python
    rating: float | None
    critique_markdown: str | None = None
    short_code: str
```

Add `critique_title` after `critique_markdown`:

```python
    rating: float | None
    critique_markdown: str | None = None
    critique_title: str | None = None
    short_code: str
```

`PhotoUpdate` currently ends with:

```python
    rating: float | None = Field(default=None, ge=0, le=10)
    critique_markdown: str | None = None
```

Add `critique_title`:

```python
    rating: float | None = Field(default=None, ge=0, le=10)
    critique_markdown: str | None = None
    critique_title: str | None = None
```

- [ ] **Step 4: Run the test again to verify it passes**

Run: `uv run pytest tests/integration/test_photos.py::test_update_photo_sets_critique_title -v`
Expected: PASS

- [ ] **Step 5: Write the REST-level test**

In `backend/tests/integration/test_api.py`, add after `test_patch_photo_sets_critique`:

```python
async def test_patch_photo_sets_critique_title(client: AsyncClient) -> None:
    created = await _create_photo(client, "c2" + "0" * 62)

    resp = await client.patch(
        f"/api/v1/photos/{created['id']}", json={"critique_title": "warm evening stall"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["critique_title"] == "warm evening stall"
```

- [ ] **Step 6: Write the failing MCP test**

In `backend/tests/mcp/test_tools.py`, add after `test_critique_photo`:

```python
async def test_critique_photo_with_title() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/j.jpg",
                checksum_sha256="j" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        critiqued = await client.call_tool(
            "critique_photo",
            {
                "photo_id_or_short_code": photo.short_code,
                "critique_markdown": "Tight, clean crop on the subject.",
                "critique_title": "cat statue, tight portrait crop",
            },
        )
    assert critiqued.isError is False
    assert critiqued.structuredContent["critique_title"] == "cat statue, tight portrait crop"
```

- [ ] **Step 7: Run the MCP test to verify it fails**

Run: `uv run pytest tests/mcp/test_tools.py::test_critique_photo_with_title -v`
Expected: FAIL — `critique_photo` doesn't accept a `critique_title` argument.

- [ ] **Step 8: Add `critique_title` to the MCP tool**

In `backend/mcp_server/tools.py`, the `critique_photo` tool currently reads:

```python
    @mcp.tool()
    async def critique_photo(photo_id_or_short_code: str, critique_markdown: str) -> dict[str, Any]:
        """Write (or replace) a photo's standalone critique — for critiquing,
        rating, and tagging a photo directly without attaching it to a Post.
        Referenced by short_code or id, same as rate_photo. Call get_photo
        first if you want to read the existing critique before overwriting it
        (this always replaces the whole field, there's no append mode). Use
        the same critique-writing approach as AI Notes (see AGENTS.md /
        Claude's Photo Journal instructions: one-line framing, what works and
        why, what's holding it back, how to improve it, name the composition
        concept, one overall rating) — and still call rate_photo separately
        with the same number, since this field alone isn't queryable data."""
        async with session_scope() as session:
            result = await photos.update_photo(
                session, photo_id_or_short_code, PhotoUpdate(critique_markdown=critique_markdown)
            )
            return _without_lqip(result.model_dump(mode="json"))
```

Replace it with:

```python
    @mcp.tool()
    async def critique_photo(
        photo_id_or_short_code: str,
        critique_markdown: str,
        critique_title: str | None = None,
    ) -> dict[str, Any]:
        """Write (or replace) a photo's standalone critique — for critiquing,
        rating, and tagging a photo directly, whether or not it's attached to
        a Post (per-photo write-ups live here now, never in a post section —
        see update_post_section's docstring). Referenced by short_code or id,
        same as rate_photo. Call get_photo first if you want to read the
        existing critique before overwriting it (this always replaces the
        whole field, there's no append mode). `critique_title` is a short
        caption (e.g. 'cat statue, tight portrait crop') shown alongside the
        photo in the Library/post view — optional but recommended, since it's
        the quick-glance label a reader sees before the full write-up. Use
        the same critique-writing approach as AGENTS.md / Claude's Photo
        Journal instructions: one-line framing, what works and why, what's
        holding it back, how to improve it, name the composition concept, one
        overall rating — and still call rate_photo separately with the same
        number, since this field alone isn't queryable data."""
        async with session_scope() as session:
            result = await photos.update_photo(
                session,
                photo_id_or_short_code,
                PhotoUpdate(critique_markdown=critique_markdown, critique_title=critique_title),
            )
            return _without_lqip(result.model_dump(mode="json"))
```

- [ ] **Step 9: Add `has_critique` to `_photo_summary`**

`list_photos`/`search_photos` return lightweight summaries via `_photo_summary`, not the full `PhotoRead` — an agent paging through a large post in batches (see `AGENTS.md`'s "Large posts" section, rewritten in Task 5) needs a cheap way to see which photos in a batch are already critiqued without a `get_photo` call per photo. In `backend/mcp_server/tools.py`, `_photo_summary` currently ends:

```python
        "lens": photo.lens,
        "rating": photo.rating,
    }
```

Change to:

```python
        "lens": photo.lens,
        "rating": photo.rating,
        "has_critique": photo.critique_markdown is not None,
    }
```

- [ ] **Step 10: Run all the new tests**

Run: `uv run pytest tests/integration/test_photos.py::test_update_photo_sets_critique_title tests/integration/test_api.py::test_patch_photo_sets_critique_title tests/mcp/test_tools.py::test_critique_photo_with_title -v`
Expected: all 3 PASS.

- [ ] **Step 11: Run the full backend suite + coverage gate + lint + types**

Run: `uv run pytest --cov=core --cov=api --cov=mcp_server --cov-report=term-missing --cov-fail-under=80`
Expected: all tests pass, coverage stays at or above 80%.

Run: `uv run ruff check .`
Expected: no errors.

Run: `uv run mypy core api mcp_server`
Expected: no errors.

- [ ] **Step 12: Commit**

```bash
git add backend/core/schemas.py backend/mcp_server/tools.py backend/tests/integration/test_photos.py backend/tests/integration/test_api.py backend/tests/mcp/test_tools.py
git commit -m "Add critique_title to PhotoRead/PhotoUpdate and critique_photo"
```

---

### Task 3: Guardrail — reject per-photo critique embedded in a post section

**Files:**
- Modify: `backend/core/errors.py`
- Modify: `backend/core/services/posts.py` (`update_post_section`, `create_post`)
- Modify: `backend/api/main.py`
- Test: `backend/tests/integration/test_posts.py`
- Test: `backend/tests/integration/test_api.py`

**Interfaces:**
- Produces: `EmbeddedPhotoCritiqueError` (new, maps to HTTP 422), raised by `core/services/posts.py::update_post_section` and `create_post` when `content_markdown` contains a `### <code>` heading matching one of the post's attached photos. Both the REST router (`api/routers/posts.py`, unchanged — it already just calls the service function) and the MCP `update_post_section`/`create_post` tools (unchanged — same reason) inherit this automatically.

- [ ] **Step 1: Add the error type**

In `backend/core/errors.py`, add after `DuplicateTagNameError`:

```python
class EmbeddedPhotoCritiqueError(Exception):
    """Raised when a post section's content contains a '### CODE' heading for
    one of the post's own attached photos — that photo's write-up belongs on
    the photo (critique_photo), not embedded in a post section."""
```

- [ ] **Step 2: Wire it to a 422 response**

In `backend/api/main.py`, the imports currently read:

```python
from core.errors import (
    DuplicatePhotoError,
    DuplicateSlugError,
    DuplicateTagNameError,
    NotFoundError,
)
```

Add `EmbeddedPhotoCritiqueError`:

```python
from core.errors import (
    DuplicatePhotoError,
    DuplicateSlugError,
    DuplicateTagNameError,
    EmbeddedPhotoCritiqueError,
    NotFoundError,
)
```

After the existing `not_found_handler`, add a new handler:

```python
@app.exception_handler(EmbeddedPhotoCritiqueError)
async def embedded_critique_handler(
    request: Request, exc: EmbeddedPhotoCritiqueError
) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})
```

- [ ] **Step 3: Write the failing service-level tests**

In `backend/tests/integration/test_posts.py`, add after `test_update_post_section_replace_and_append`:

```python
async def test_update_post_section_rejects_embedded_photo_critique(
    db_session: AsyncSession,
) -> None:
    created = await posts.create_post(
        db_session, PostCreate(title="Guard Post", post_date="2026-01-01")
    )
    photo_id = await _make_photo(db_session, "3" * 64)
    updated = await posts.add_photos_to_post(db_session, created.id, [photo_id])
    code = updated.photos[0].short_code

    with pytest.raises(EmbeddedPhotoCritiqueError):
        await posts.update_post_section(
            db_session, created.id, "ai_notes", f"### {code} — a photo\n\nSome critique text."
        )


async def test_update_post_section_allows_unrelated_heading_text(
    db_session: AsyncSession,
) -> None:
    created = await posts.create_post(
        db_session, PostCreate(title="Unrelated Heading Post", post_date="2026-01-01")
    )
    result = await posts.update_post_section(
        db_session, created.id, "ai_notes", "### Not a code — just a regular heading"
    )
    assert "Not a code" in result.content_markdown


async def test_create_post_rejects_embedded_photo_critique(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(
        db_session,
        PhotoCreate(
            source_type=SourceType.local,
            source_ref="inbox/guard.jpg",
            checksum_sha256="5" * 64,
            mime_type="image/jpeg",
            width=100,
            height=100,
        ),
    )
    with pytest.raises(EmbeddedPhotoCritiqueError):
        await posts.create_post(
            db_session,
            PostCreate(
                title="Guard Create Post",
                post_date="2026-01-01",
                photo_ids=[str(photo.id)],
                sections={"ai_notes": f"### {photo.short_code} — a photo\n\nSome critique text."},
            ),
        )
```

Add the needed imports at the top of `tests/integration/test_posts.py` (it already imports `NotFoundError` from `core.errors` and `photos` from `core.services` — extend both):

```python
from core.errors import EmbeddedPhotoCritiqueError, NotFoundError
```

(`PhotoCreate` and `SourceType` are already imported in this file per the existing `_make_photo` helper's use of them.)

- [ ] **Step 4: Run the tests to verify they fail**

From `backend/`:
Run: `uv run pytest tests/integration/test_posts.py -k "embedded_photo_critique or unrelated_heading" -v`
Expected: the two "rejects" tests FAIL (no validation exists yet — they raise `NotFoundError`-free success instead of `EmbeddedPhotoCritiqueError`, so `pytest.raises` fails); the "allows_unrelated_heading" test PASSES already (nothing rejects it yet) — that's fine, it stays passing after the guard is added too.

- [ ] **Step 5: Add the guard to `core/services/posts.py`**

The file currently imports:

```python
from core.errors import NotFoundError
from core.models import Post, PostPhoto, PostSection, PostTag, SectionTemplate
```

Change to:

```python
from core.errors import EmbeddedPhotoCritiqueError, NotFoundError
from core.models import Photo, Post, PostPhoto, PostSection, PostTag, SectionTemplate
```

Add this helper near the top of the file, after `_slugify`/`_unique_slug` (before `_post_detail_query`):

```python
_HEADING_CODE_RE = re.compile(r"^###\s+([A-Z0-9]{4})\b", re.MULTILINE)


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
```

Now wire it into `update_post_section`. It currently reads:

```python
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

    section = await session.scalar(
```

Add the guard check right after resolving the template (before the `section = ...` lookup):

```python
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
```

Now `create_post`. It currently reads:

```python
async def create_post(session: AsyncSession, data: PostCreate) -> PostDetailRead:
    slug = await _unique_slug(session, data.title)
    post = Post(title=data.title, slug=slug, post_date=data.post_date)
    session.add(post)
    await session.flush()

    for position, photo_ref in enumerate(data.photo_ids):
        photo = await resolve_photo(session, photo_ref)
        session.add(PostPhoto(post_id=post.id, photo_id=photo.id, position=position))

    for section_key, content_markdown in data.sections.items():
        template = await session.scalar(
            select(SectionTemplate).where(SectionTemplate.key == section_key)
        )
        if template is None:
            raise NotFoundError(f"No section template found with key {section_key!r}")
        session.add(
```

Change to track attached codes as photos are resolved, and check each section before creating it:

```python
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
```

- [ ] **Step 6: Run the tests again to verify they pass**

Run: `uv run pytest tests/integration/test_posts.py -k "embedded_photo_critique or unrelated_heading" -v`
Expected: all 3 PASS.

- [ ] **Step 7: Write the REST-level 422 test**

In `backend/tests/integration/test_api.py`, add after `test_update_post_section` (the existing REST section test):

```python
async def test_update_post_section_rejects_embedded_photo_critique_returns_422(
    client: AsyncClient,
) -> None:
    post = (
        await client.post(
            "/api/v1/posts", json={"title": "Guard REST Post", "post_date": "2026-01-01"}
        )
    ).json()
    photo = await _create_photo(client, "d1" + "0" * 62)
    await client.post(f"/api/v1/posts/{post['id']}/photos", json={"photo_ids": [photo["id"]]})

    resp = await client.put(
        f"/api/v1/posts/{post['id']}/sections/ai_notes",
        json={
            "content_markdown": f"### {photo['short_code']} — a photo\n\nSome critique text.",
            "mode": "replace",
        },
    )
    assert resp.status_code == 422
```

- [ ] **Step 8: Run the full test suite + coverage gate + lint + types**

From `backend/`:
Run: `uv run pytest --cov=core --cov=api --cov=mcp_server --cov-report=term-missing --cov-fail-under=80`
Expected: all tests pass, coverage stays at or above 80%.

Run: `uv run ruff check .`
Expected: no errors.

Run: `uv run mypy core api mcp_server`
Expected: no errors.

- [ ] **Step 9: Commit**

```bash
git add backend/core/errors.py backend/core/services/posts.py backend/api/main.py backend/tests/integration/test_posts.py backend/tests/integration/test_api.py
git commit -m "Reject per-photo critique headings embedded in post sections"
```

---

### Task 4: Migration script

**Files:**
- Create: `backend/scripts/__init__.py` (empty)
- Create: `backend/scripts/migrate_critique_to_photos.py`
- Test: `backend/tests/unit/test_migrate_critique_to_photos.py`
- Test: `backend/tests/integration/test_migrate_critique_to_photos.py`

**Interfaces:**
- Consumes: `Photo.critique_markdown`/`critique_title` (Task 1/2), `core.db.get_session_factory`, `core.models.{Photo, Post, PostPhoto, PostSection, SectionTemplate}`.
- Produces: `_parse_ai_notes(content: str) -> ParsedAiNotes`, `build_plan(session) -> list[PostPlan]`, `apply_plan(session, plans) -> None`, `print_report(plans) -> None` — pure/DB functions Task 9 runs against the real dataset. No other task consumes this module's internals.

- [ ] **Step 1: Write the failing unit tests for the parser**

Create `backend/tests/unit/test_migrate_critique_to_photos.py`:

```python
from scripts.migrate_critique_to_photos import _parse_ai_notes


def test_parse_single_photo_block() -> None:
    content = (
        "Opening framing paragraph about the set.\n\n"
        "### C0KY — food stall window with festoon bulbs\n\n"
        "This is a warm evening stall shot.\n\n"
        "7/10 — solid warm light."
    )
    parsed = _parse_ai_notes(content)

    assert parsed.intro == "Opening framing paragraph about the set."
    assert len(parsed.blocks) == 1
    block = parsed.blocks[0]
    assert block.short_code == "C0KY"
    assert block.critique_title == "food stall window with festoon bulbs"
    assert block.critique_markdown == "This is a warm evening stall shot.\n\n7/10 — solid warm light."
    assert parsed.wrapup == ""
    assert parsed.unparsed_headings == []


def test_parse_multiple_photos_preserves_order() -> None:
    content = (
        "### AAAA — first\n\nFirst body.\n\n"
        "### BBBB — second\n\nSecond body."
    )
    parsed = _parse_ai_notes(content)

    assert [b.short_code for b in parsed.blocks] == ["AAAA", "BBBB"]
    assert parsed.blocks[0].critique_markdown == "First body."
    assert parsed.blocks[1].critique_markdown == "Second body."


def test_parse_multi_code_heading_keeps_only_first_code() -> None:
    content = "### LM4E / 69PA — convex mirror reflecting the market\n\nShared body text."
    parsed = _parse_ai_notes(content)

    assert len(parsed.blocks) == 1
    assert parsed.blocks[0].short_code == "LM4E"


def test_parse_trailing_wrapup_section() -> None:
    content = (
        "### R90C — cat statue, tight portrait crop\n\n"
        "An even tighter crop.\n\n"
        "6.5/10 — the tightest, cleanest version.\n\n"
        "## Looking across these photos\n\n"
        "A real pattern across the set, and one thing to try next time."
    )
    parsed = _parse_ai_notes(content)

    assert len(parsed.blocks) == 1
    assert parsed.blocks[0].critique_markdown == (
        "An even tighter crop.\n\n6.5/10 — the tightest, cleanest version."
    )
    assert parsed.wrapup == (
        "## Looking across these photos\n\n"
        "A real pattern across the set, and one thing to try next time."
    )


def test_parse_strips_batch_dividers() -> None:
    content = (
        "## Batch 1\n\n"
        "### AAAA — first\n\nFirst body.\n\n"
        "## Batch 2\n\n"
        "### BBBB — second\n\nSecond body."
    )
    parsed = _parse_ai_notes(content)

    assert parsed.intro == ""
    assert [b.short_code for b in parsed.blocks] == ["AAAA", "BBBB"]
    assert parsed.blocks[0].critique_markdown == "First body."
    assert parsed.blocks[1].critique_markdown == "Second body."
    assert parsed.wrapup == ""


def test_parse_heading_with_no_code_is_reported_unparsed() -> None:
    content = "### Not a real code heading\n\nSome text."
    parsed = _parse_ai_notes(content)

    assert parsed.blocks == []
    assert parsed.unparsed_headings == ["Not a real code heading"]


def test_parse_no_headings_at_all_is_pure_intro() -> None:
    content = "Just some plain post-level prose, no photo headings at all."
    parsed = _parse_ai_notes(content)

    assert parsed.intro == content
    assert parsed.blocks == []
    assert parsed.wrapup == ""
```

- [ ] **Step 2: Run the tests to verify they fail**

From `backend/`:
Run: `uv run pytest tests/unit/test_migrate_critique_to_photos.py -v`
Expected: FAIL — `scripts.migrate_critique_to_photos` doesn't exist yet.

- [ ] **Step 3: Create the scripts package init**

```bash
touch scripts/__init__.py
```

- [ ] **Step 4: Write the parser**

Create `backend/scripts/migrate_critique_to_photos.py`:

```python
"""One-time backfill: extract per-photo critique text embedded in each post's
ai_notes section (the '### CODE — description' convention, see AGENTS.md's
former "How to write the critique" section) into
Photo.critique_markdown/critique_title, and shrink each post's ai_notes
section down to just its intro + wrap-up prose. See the design spec at
docs/superpowers/specs/2026-08-02-critique-single-source-of-truth-design.md
for the full rationale.

Dry-run by default (prints a report, writes nothing). Pass --apply to
actually write the changes. Idempotent: a photo that already has
critique_markdown set is skipped and reported, never overwritten.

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


@dataclass
class ParsedBlock:
    short_code: str
    critique_title: str | None
    critique_markdown: str


@dataclass
class ParsedAiNotes:
    intro: str
    blocks: list[ParsedBlock]
    wrapup: str
    unparsed_headings: list[str]


def _parse_heading(heading_line: str) -> tuple[str | None, str | None]:
    """Returns (short_code, critique_title) from a heading's text (already
    stripped of its literal '### ' prefix). Only the first code in a
    multi-code heading (e.g. 'LM4E / 69PA — ...') is treated as the keeper,
    matching MarkdownRenderer.tsx's extractHeadingCodes convention."""
    code_match = _CODE_RE.search(heading_line)
    if code_match is None:
        return None, None
    code = code_match.group(1)
    _, _, rest = heading_line.partition("—")
    title = rest.strip() or None
    return code, title


def _parse_ai_notes(content: str) -> ParsedAiNotes:
    """Batch dividers ('## Batch N') are stripped first since they're a pure
    writing-process artifact (see AGENTS.md's old batched-critique workflow)
    — real content never intentionally contains them. After stripping, the
    only remaining '## ' line (if any) is the true wrap-up, and it can only
    appear inside the last '### ' block's body."""
    content = _BATCH_DIVIDER_RE.sub("", content)
    pieces = _HEADING_SPLIT_RE.split(content)
    intro = pieces[0].strip()

    blocks: list[ParsedBlock] = []
    unparsed_headings: list[str] = []
    wrapup = ""
    photo_chunks = pieces[1:]
    for i, chunk in enumerate(photo_chunks):
        heading_line, _, body = chunk.partition("\n")
        heading_line = heading_line.strip()
        code, title = _parse_heading(heading_line)
        if code is None:
            unparsed_headings.append(heading_line)
            continue
        is_last = i == len(photo_chunks) - 1
        if is_last:
            wrapup_match = _H2_RE.search(body)
            if wrapup_match:
                wrapup = body[wrapup_match.start() :].strip()
                body = body[: wrapup_match.start()]
        blocks.append(ParsedBlock(short_code=code, critique_title=title, critique_markdown=body.strip()))

    return ParsedAiNotes(intro=intro, blocks=blocks, wrapup=wrapup, unparsed_headings=unparsed_headings)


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
            new_ai_notes_content=parsed.intro,
            unparsed_headings=parsed.unparsed_headings,
        )
        if parsed.wrapup:
            plan.new_ai_notes_content = (
                f"{plan.new_ai_notes_content}\n\n{parsed.wrapup}"
                if plan.new_ai_notes_content
                else parsed.wrapup
            )

        for block in parsed.blocks:
            photo = attached_by_code.get(block.short_code)
            if photo is None:
                plan.skipped_not_attached.append(block.short_code)
                continue
            if photo.critique_markdown is not None:
                plan.skipped_already_critiqued.append(block.short_code)
                continue
            plan.updates.append(
                PhotoUpdatePlan(
                    photo_id=str(photo.id),
                    short_code=block.short_code,
                    critique_title=block.critique_title,
                    critique_markdown=block.critique_markdown,
                )
            )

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
        print(f"{total_skipped_already} headings skipped (photo already has critique_markdown):")
        for plan in plans:
            for code in plan.skipped_already_critiqued:
                print(f"  - {plan.post_title!r} ({plan.post_id}): {code}")
    if total_skipped_attached:
        print(f"{total_skipped_attached} headings skipped (short_code not attached to this post):")
        for plan in plans:
            for code in plan.skipped_not_attached:
                print(f"  - {plan.post_title!r} ({plan.post_id}): {code}")
    if total_unparsed:
        print(f"{total_unparsed} headings skipped (no parseable short_code):")
        for plan in plans:
            for heading in plan.unparsed_headings:
                print(f"  - {plan.post_title!r} ({plan.post_id}): {heading!r}")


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
```

- [ ] **Step 5: Run the unit tests to verify they pass**

Run: `uv run pytest tests/unit/test_migrate_critique_to_photos.py -v`
Expected: all 7 PASS.

- [ ] **Step 6: Write the failing integration test**

Create `backend/tests/integration/test_migrate_critique_to_photos.py`:

```python
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import PostSection, SectionTemplate, SourceType
from core.schemas import PhotoCreate, PhotoUpdate, PostCreate
from core.services import photos, posts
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
    template = await session.scalar(select(SectionTemplate).where(SectionTemplate.key == "ai_notes"))
    assert template is not None
    return template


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
    await photos.update_photo(db_session, photo_id, PhotoUpdate(critique_markdown="Already written."))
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
```

- [ ] **Step 7: Run the integration tests to verify they pass**

Run: `uv run pytest tests/integration/test_migrate_critique_to_photos.py -v`
Expected: both PASS.

- [ ] **Step 8: Run the full backend suite + coverage gate + lint + types**

Run: `uv run pytest --cov=core --cov=api --cov=mcp_server --cov-report=term-missing --cov-fail-under=80`
Expected: all tests pass, coverage stays at or above 80%. Note: `scripts/` itself isn't in the `--cov` flags (matching how `scripts/dump_openapi.py` isn't covered either) — its logic is still fully exercised by the unit + integration tests above, just not counted toward the gate.

Run: `uv run ruff check .`
Expected: no errors.

Run: `uv run mypy core api mcp_server scripts`
Expected: no errors. (Adding `scripts` here, unlike the coverage command, since type-checking the migration script before it touches real data is worth the one extra argument.)

- [ ] **Step 9: Commit**

```bash
git add backend/scripts/__init__.py backend/scripts/migrate_critique_to_photos.py backend/tests/unit/test_migrate_critique_to_photos.py backend/tests/integration/test_migrate_critique_to_photos.py
git commit -m "Add migrate_critique_to_photos backfill script"
```

---

### Task 5: Update `get_post` docstring and AGENTS.md

**Files:**
- Modify: `backend/mcp_server/tools.py` (`get_post` docstring)
- Modify: `AGENTS.md`

**Interfaces:** Documentation only — no code interfaces produced or consumed.

- [ ] **Step 1: Update `get_post`'s docstring**

In `backend/mcp_server/tools.py`, `get_post` currently reads:

```python
    @mcp.tool()
    async def get_post(post_id: str) -> dict[str, Any]:
        """Full post with sections, photos, and tags. Each photo includes
        `medium_local_path` — see get_photo's docstring for what it's for.
        The `photos` list here always includes every photo on the post, with no
        paging — fine for reading sections/tags/metadata, but for a post with
        many photos (100s), don't loop over this field to critique each one.
        See list_photos's docstring for the batched (10-at-a-time) pattern."""
```

Add a paragraph about where critique lives:

```python
    @mcp.tool()
    async def get_post(post_id: str) -> dict[str, Any]:
        """Full post with sections, photos, and tags. Each photo includes
        `medium_local_path` — see get_photo's docstring for what it's for.
        The `photos` list here always includes every photo on the post, with no
        paging — fine for reading sections/tags/metadata, but for a post with
        many photos (100s), don't loop over this field to critique each one.
        See list_photos's docstring for the batched (10-at-a-time) pattern.

        A photo's individual critique write-up lives on the photo itself —
        `photos[].critique_markdown`/`critique_title` — not in `sections`.
        The `ai_notes` section here is only the post-level framing: an
        opening paragraph and (optionally) a closing 'looking across these
        photos' synthesis. Reading a post's full critique means combining
        both: the ai_notes section's intro, then each photo's own
        critique_markdown in `photos` order, then anything in ai_notes after
        that."""
```

- [ ] **Step 2: Rewrite `### Tools available`'s `critique_photo` bullet**

In `AGENTS.md`, replace:

```
- `critique_photo(photo_id_or_short_code, critique_markdown)` records a photo's critique directly on the photo — no Post required. Always replaces the whole field (no append mode); call `get_photo` first if you need to read what's there before overwriting it.
```

with:

```
- `critique_photo(photo_id_or_short_code, critique_markdown, critique_title=None)` records a photo's critique directly on the photo — this is now the *only* place a photo's individual write-up goes, whether or not it's attached to a post. Always replaces the whole field (no append mode); call `get_photo` first if you need to read what's there before overwriting it. `critique_title` is a short caption shown alongside the photo.
```

- [ ] **Step 3: Rewrite `### Large posts (100s of photos)`**

Replace the entire section (from `### Large posts (100s of photos)` through the paragraph ending "...tempt you into merging photos back together just to keep the response shorter.") with:

```
### Large posts (100s of photos)

Don't call `get_post` and then loop over its embedded `photos` list to critique each one — that field always returns every photo on the post with no paging, and on a post with hundreds of photos that response can get large enough to blow past your own tool-result limits.

Instead, work in batches of ~10:

1. Call `get_post` once, just for the title/date/tags/ai_notes framing — ignore its `photos` field on a large post.
2. Call `list_photos(post_id=<id>, limit=10, offset=0)` to get the first 10 photos (short_code, thumbnail, camera info, existing rating, `has_critique` — enough to plan the batch and skip anything already done, without a full `get_photo` per photo).
3. For each of those 10 that isn't already critiqued: `get_photo_image` to actually see it, then `critique_photo` it (with `critique_title`), `rate_photo` it, `add_tags` it.
4. Call `list_photos` again with `offset=10`, then `offset=20`, and so on until a call returns fewer than 10 photos (that's the last batch).
5. Only after the last batch, write the post-level "looking across these photos" synthesis (see below) via `update_post_section(section_key="ai_notes", mode="append")` — this is the *only* thing that still goes into a post section; individual write-ups never do, so there's no need to accumulate or batch-append them into a shared document anymore.

For a small post (under ~20-30 photos) this is overkill — `list_photos(post_id=...)` with no limit, or even `get_post`'s embedded list, is fine, don't bother batching.

Since every photo gets its own individual write-up (no clustering — see "How to write the critique"), a burst of 10 near-identical shots is 10 separate `critique_photo` calls, not 1. This makes batching matter more than it used to, not less — don't let a long burst tempt you into merging photos back together just to keep the response shorter.
```

- [ ] **Step 4: Rewrite `### Where feedback goes`**

Replace the whole section with:

```
### Where feedback goes

- **A photo's individual write-up always goes on the photo**, via `critique_photo` — whether or not it's attached to a post. Never write a `### CODE — description` heading into a post section; `update_post_section` rejects that (it'll tell you to use `critique_photo` instead).
- **A post's `ai_notes` section is only the post-level framing** — an opening sentence or two, and (once you've gone through every photo) a closing "looking across these photos" synthesis. Nothing per-photo goes there.
- **`my_notes` is the user's.** Never write to it, never edit it, never summarize or paraphrase it back to them unless explicitly asked to. Treat it as read-only context for understanding what they were going for, not something you contribute to.

If My Notes has content, use it as context for whether a photo achieved the user's intent — but each photo's critique should still stand on its own if My Notes is empty.
```

(This also removes the now-redundant paragraph about "if the user points you at a single photo" — that's no longer a special case now that `critique_photo` is *always* where individual write-ups go, post or no post.)

- [ ] **Step 5: Update `### How to write the critique`'s heading/tool-call references**

The section currently says (among the six-point shape and the closing paragraphs): "give each its own `### CODE — description` heading, its own six-point writeup, and its own `rate_photo` call" and "Every time you state a rating in the text, also call `rate_photo`..." and "close with a short **'looking across these photos'** section". Update the heading-convention sentence specifically — replace:

```
Instead, write like a photographer friend looking over their shoulder and thinking out loud. **Every photo gets its own write-up, one at a time — no clustering.** Even if two or three photos are near-identical takes of the same scene a few seconds apart, don't merge them into one combined section; give each its own `### CODE — description` heading, its own six-point writeup, and its own `rate_photo` call. It's fine (good, even) to reference a sibling shot by short_code within the text — "compare to X4F1, taken three seconds later" — that still renders as a hover preview in the app's UI. What's not fine is skipping a photo's own heading because a similar one was already covered.
```

with:

```
Instead, write like a photographer friend looking over their shoulder and thinking out loud. **Every photo gets its own write-up, one at a time — no clustering.** Even if two or three photos are near-identical takes of the same scene a few seconds apart, don't merge them into one write-up; give each its own `critique_photo` call (with its own `critique_title`), its own six-point writeup, and its own `rate_photo` call. It's fine (good, even) to reference a sibling shot by short_code within the text — "compare to X4F1, taken three seconds later" — that still renders as a hover preview in the app's UI. What's not fine is skipping a photo because a similar one was already covered.
```

Leave the six-point shape (points 1-6) and the rating/wrap-up paragraphs after it as-is — they describe the *content* of a write-up, which hasn't changed, only *where* it's saved.

- [ ] **Step 6: Commit**

```bash
git add backend/mcp_server/tools.py AGENTS.md
git commit -m "Update get_post docstring and AGENTS.md for photo-owned critique"
```

---

### Task 6: Regenerate OpenAPI schema and frontend types

**Files:**
- Modify (generated, do not hand-edit): `frontend/openapi.json`, `frontend/src/api/schema.d.ts`

**Interfaces:**
- Consumes: `PhotoRead`/`PhotoUpdate` with `critique_title` (Task 2).
- Produces: `components['schemas']['PhotoRead']['critique_title']` and `components['schemas']['PhotoUpdate']['critique_title']` (both `string | null`, optional key) — Task 7's frontend work imports these.

- [ ] **Step 1: Dump the OpenAPI schema**

From `backend/`:
Run: `uv run python scripts/dump_openapi.py`
Expected: exits 0, writes `frontend/openapi.json`.

- [ ] **Step 2: Regenerate the TypeScript client types**

From `frontend/`:
Run: `npm run generate:api`
Expected: exits 0, rewrites `frontend/src/api/schema.d.ts`.

- [ ] **Step 3: Verify the new field appears**

Run: `grep -n "critique_title" src/api/schema.d.ts`
Expected: two matches (`PhotoRead`, `PhotoUpdate`), both `critique_title?: string | null;`.

- [ ] **Step 4: Typecheck**

Run: `npm run typecheck`
Expected: exits 0.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/api/schema.d.ts
git commit -m "Regenerate frontend types for critique_title"
```

---

### Task 7: `postCritique` split helper + `PostCritiqueSection` component

**Files:**
- Create: `frontend/src/lib/postCritique.ts`
- Create: `frontend/src/components/PostCritiqueSection.tsx`
- Test: `frontend/src/__tests__/postCritique.test.ts`
- Test: `frontend/src/__tests__/PostCritiqueSection.test.tsx`

**Interfaces:**
- Consumes: `PhotoRead` (with `critique_markdown`/`critique_title`, Task 6), `useUpdatePostSection` (`@/api/hooks/usePosts`, existing, unchanged), `MarkdownRenderer`, `LazyImage`, `mediaUrl`, `cn` (all existing, unchanged).
- Produces: `splitCritiqueFrame(content: string): { intro: string; wrapup: string }`; `PostCritiqueSection` component, props `{ postId: string; sectionKey: string; label: string; initialContent: string; photos: PhotoRead[]; clickToEdit?: boolean; onPhotoClick?: (photo: PhotoRead) => void }` (same prop shape as `SectionEditor`, for drop-in use in `PostEditor.tsx`). Consumed by Task 8.

- [ ] **Step 1: Write the failing test for `splitCritiqueFrame`**

Create `frontend/src/__tests__/postCritique.test.ts`:

```typescript
import { describe, expect, it } from 'vitest'

import { splitCritiqueFrame } from '@/lib/postCritique'

describe('splitCritiqueFrame', () => {
  it('treats everything as intro when there is no wrap-up heading', () => {
    const result = splitCritiqueFrame('Just an opening paragraph, no wrap-up.')
    expect(result).toEqual({ intro: 'Just an opening paragraph, no wrap-up.', wrapup: '' })
  })

  it('splits intro from a trailing ## heading', () => {
    const content =
      'Opening paragraph.\n\n## Looking across these photos\n\nA real pattern across the set.'
    const result = splitCritiqueFrame(content)
    expect(result.intro).toBe('Opening paragraph.')
    expect(result.wrapup).toBe('## Looking across these photos\n\nA real pattern across the set.')
  })

  it('returns empty strings for empty content', () => {
    expect(splitCritiqueFrame('')).toEqual({ intro: '', wrapup: '' })
  })
})
```

- [ ] **Step 2: Run it to verify it fails**

From `frontend/`:
Run: `npm run test -- --run src/__tests__/postCritique.test.ts`
Expected: FAIL — `Cannot find module '@/lib/postCritique'`.

- [ ] **Step 3: Implement `splitCritiqueFrame`**

Create `frontend/src/lib/postCritique.ts`:

```typescript
const WRAPUP_HEADING_RE = /^##\s/m

/** Splits a post's (post-migration, per-photo-block-free) ai_notes section
 * content into its intro and wrap-up halves — everything before the first
 * '## ' line is intro, that line onward is the wrap-up. Matches the
 * convention documented in the design spec and used by
 * scripts/migrate_critique_to_photos.py on the backend (independently
 * implemented there in Python — this is the frontend's read of the same
 * convention, not a shared module, since the two languages don't share code
 * in this project). */
export function splitCritiqueFrame(content: string): { intro: string; wrapup: string } {
  const match = WRAPUP_HEADING_RE.exec(content)
  if (!match) {
    return { intro: content, wrapup: '' }
  }
  return {
    intro: content.slice(0, match.index).trim(),
    wrapup: content.slice(match.index).trim(),
  }
}
```

- [ ] **Step 4: Run the test again to verify it passes**

Run: `npm run test -- --run src/__tests__/postCritique.test.ts`
Expected: all 3 PASS.

- [ ] **Step 5: Write the failing test for `PostCritiqueSection`**

Create `frontend/src/__tests__/PostCritiqueSection.test.tsx`:

```tsx
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/api/client'
import { PostCritiqueSection } from '@/components/PostCritiqueSection'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

function makePhoto(overrides: Partial<PhotoRead> = {}): PhotoRead {
  return {
    id: '11111111-1111-1111-1111-111111111111',
    source_type: 'local',
    source_ref: 'inbox/a.jpg',
    storage_path: 'ab/abc.jpg',
    checksum_sha256: 'a'.repeat(64),
    mime_type: 'image/jpeg',
    width: 800,
    height: 600,
    taken_at: null,
    camera_make: null,
    camera_model: null,
    lens: null,
    focal_length_mm: null,
    aperture: null,
    shutter_speed: null,
    iso: null,
    gps_lat: null,
    gps_lng: null,
    rating: null,
    short_code: 'A1B2',
    thumb_path: 'ab/abc_thumb.jpg',
    medium_path: 'ab/abc_medium.jpg',
    lqip_base64: null,
    imported_at: '2026-01-15T10:00:00Z',
    created_at: '2026-01-15T10:00:00Z',
    updated_at: '2026-01-15T10:00:00Z',
    tags: [],
    posts: [],
    ...overrides,
  }
}

function renderWithClient(ui: React.ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('PostCritiqueSection', () => {
  it('renders intro, then each photo critique block, then wrap-up', () => {
    renderWithClient(
      <PostCritiqueSection
        postId="p1"
        sectionKey="ai_notes"
        label="AI Notes"
        initialContent="Opening paragraph.\n\n## Looking across these photos\n\nA real pattern."
        photos={[
          makePhoto({
            id: 'photo-1',
            short_code: 'C0KY',
            critique_title: 'food stall window',
            critique_markdown: 'Warm light shot.',
          }),
        ]}
      />,
    )

    expect(screen.getByText('Opening paragraph.')).toBeInTheDocument()
    expect(screen.getByText(/C0KY/)).toBeInTheDocument()
    expect(screen.getByText(/food stall window/)).toBeInTheDocument()
    expect(screen.getByText('Warm light shot.')).toBeInTheDocument()
    expect(screen.getByText('A real pattern.')).toBeInTheDocument()
  })

  it('skips photos with no critique_markdown', () => {
    renderWithClient(
      <PostCritiqueSection
        postId="p1"
        sectionKey="ai_notes"
        label="AI Notes"
        initialContent=""
        photos={[makePhoto({ short_code: 'ZZZZ', critique_markdown: null })]}
      />,
    )
    expect(screen.queryByText(/ZZZZ/)).not.toBeInTheDocument()
  })

  it('saves the frame text (not per-photo blocks) on blur when changed', async () => {
    const putSpy = vi.spyOn(apiClient, 'PUT').mockResolvedValue({
      data: { id: 's1', section_template_id: 't1', content_markdown: 'Updated intro.', updated_at: '' },
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.PUT>>)

    renderWithClient(
      <PostCritiqueSection
        postId="p1"
        sectionKey="ai_notes"
        label="AI Notes"
        initialContent="Old intro."
        photos={[]}
      />,
    )

    await userEvent.click(screen.getByText('Old intro.'))
    const textarea = screen.getByRole('textbox')
    await userEvent.clear(textarea)
    await userEvent.type(textarea, 'Updated intro.')
    await userEvent.tab()

    expect(putSpy).toHaveBeenCalledWith(
      '/api/v1/posts/{post_id}/sections/{section_key}',
      expect.objectContaining({
        params: { path: { post_id: 'p1', section_key: 'ai_notes' } },
        body: { content_markdown: 'Updated intro.', mode: 'replace' },
      }),
    )
  })
})
```

- [ ] **Step 6: Run it to verify it fails**

Run: `npm run test -- --run src/__tests__/PostCritiqueSection.test.tsx`
Expected: FAIL — `Cannot find module '@/components/PostCritiqueSection'`.

- [ ] **Step 7: Implement `PostCritiqueSection`**

Create `frontend/src/components/PostCritiqueSection.tsx`:

```tsx
import { Pencil } from 'lucide-react'
import { useState } from 'react'

import { useUpdatePostSection } from '@/api/hooks/usePosts'
import { LazyImage } from '@/components/LazyImage'
import { MarkdownRenderer } from '@/components/MarkdownRenderer'
import { mediaUrl } from '@/lib/media'
import { splitCritiqueFrame } from '@/lib/postCritique'
import { cn } from '@/lib/utils'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

/** One photo's write-up, read directly from `photo.critique_markdown` /
 * `critique_title` — never from the post section's own content, since that
 * no longer holds per-photo text (see the design spec). Always read-only
 * here; editing a photo's critique happens on its own detail page. */
function PhotoCritiqueBlock({
  photo,
  onPhotoClick,
}: {
  photo: PhotoRead
  onPhotoClick?: (photo: PhotoRead) => void
}) {
  if (!photo.critique_markdown) return null

  return (
    <div className="mb-10 flex flex-col items-start gap-6 sm:flex-row">
      <div
        role={onPhotoClick ? 'button' : undefined}
        tabIndex={onPhotoClick ? 0 : undefined}
        onClick={() => onPhotoClick?.(photo)}
        className={cn(
          'w-full shrink-0 overflow-hidden rounded-lg border border-border sm:sticky sm:top-6 sm:w-[26rem]',
          onPhotoClick && 'cursor-pointer',
        )}
      >
        <LazyImage
          src={photo.medium_path ? mediaUrl(photo.medium_path) : null}
          lqip={photo.lqip_base64}
          alt={photo.short_code}
          aspectRatio={`${photo.width} / ${photo.height}`}
        />
      </div>
      <div className="min-w-0 flex-1">
        <h3 className="mb-3 font-serif text-xl text-foreground">
          {photo.short_code}
          {photo.critique_title ? ` — ${photo.critique_title}` : ''}
        </h3>
        <MarkdownRenderer content={photo.critique_markdown} />
      </div>
    </div>
  )
}

export function PostCritiqueSection({
  postId,
  sectionKey,
  label,
  initialContent,
  photos,
  clickToEdit = true,
  onPhotoClick,
}: {
  postId: string
  sectionKey: string
  label: string
  initialContent: string
  photos: PhotoRead[]
  clickToEdit?: boolean
  onPhotoClick?: (photo: PhotoRead) => void
}) {
  const [content, setContent] = useState(initialContent)
  const [editing, setEditing] = useState(false)
  const [syncedContent, setSyncedContent] = useState(initialContent)
  const mutation = useUpdatePostSection(postId)

  if (initialContent !== syncedContent) {
    setSyncedContent(initialContent)
    setContent(initialContent)
  }

  const save = () => {
    setEditing(false)
    if (content === initialContent) return
    mutation.mutate({ sectionKey, content_markdown: content, mode: 'replace' })
  }

  const { intro, wrapup } = splitCritiqueFrame(content)
  const hasAnyCritique = photos.some((p) => p.critique_markdown)

  return (
    <section className="group/section mb-12">
      <div className="mb-3 flex items-center gap-2">
        <h3 className="eyebrow">{label}</h3>
        {!editing ? (
          <button
            type="button"
            onClick={() => setEditing(true)}
            aria-label={`Edit ${label}`}
            className="text-muted-foreground opacity-0 transition-opacity hover:text-accent group-hover/section:opacity-100"
          >
            <Pencil className="size-3.5" />
          </button>
        ) : null}
      </div>

      {editing ? (
        <textarea
          autoFocus
          rows={6}
          value={content}
          onChange={(event) => setContent(event.target.value)}
          onBlur={save}
          className="prose-section -m-3 w-[calc(100%+1.5rem)] resize-y rounded-lg border border-border bg-transparent p-3 outline-none focus:border-accent"
        />
      ) : (
        <>
          {intro ? (
            <div
              role={clickToEdit ? 'button' : undefined}
              tabIndex={clickToEdit ? 0 : undefined}
              onClick={clickToEdit ? () => setEditing(true) : undefined}
              onKeyDown={
                clickToEdit ? (event) => event.key === 'Enter' && setEditing(true) : undefined
              }
              className={
                clickToEdit
                  ? '-m-3 mb-6 cursor-text rounded-lg p-3 transition-colors hover:bg-muted/40'
                  : 'mb-6'
              }
            >
              <MarkdownRenderer content={intro} />
            </div>
          ) : !hasAnyCritique ? (
            <button
              type="button"
              onClick={() => setEditing(true)}
              className="prose-section -m-3 block rounded-lg p-3 text-left italic text-muted-foreground transition-colors hover:bg-muted/40"
            >
              Click to write…
            </button>
          ) : null}

          {photos.map((photo) => (
            <PhotoCritiqueBlock key={photo.id} photo={photo} onPhotoClick={onPhotoClick} />
          ))}

          {wrapup ? <MarkdownRenderer content={wrapup} /> : null}
        </>
      )}
    </section>
  )
}
```

- [ ] **Step 8: Run the tests again to verify they pass**

Run: `npm run test -- --run src/__tests__/PostCritiqueSection.test.tsx`
Expected: all 3 PASS.

- [ ] **Step 9: Typecheck and lint**

Run: `npm run typecheck`
Expected: exits 0.

Run: `npm run lint`
Expected: exits 0 (aside from the pre-existing unrelated `button.tsx` warning).

- [ ] **Step 10: Commit**

```bash
git add frontend/src/lib/postCritique.ts frontend/src/components/PostCritiqueSection.tsx frontend/src/__tests__/postCritique.test.ts frontend/src/__tests__/PostCritiqueSection.test.tsx
git commit -m "Add PostCritiqueSection: intro -> per-photo blocks -> wrap-up"
```

---

### Task 8: Wire `PostEditor` to use `PostCritiqueSection` for `ai_notes`

**Files:**
- Modify: `frontend/src/pages/PostEditor.tsx`

**Interfaces:**
- Consumes: `PostCritiqueSection` (Task 7).

- [ ] **Step 1: Import it**

In `frontend/src/pages/PostEditor.tsx`, add to the imports:

```tsx
import { PostCritiqueSection } from '@/components/PostCritiqueSection'
```

- [ ] **Step 2: Branch the section loop by template key**

The file currently renders every section template the same way:

```tsx
      {templates?.map((template) => (
        <SectionEditor
          key={template.id}
          postId={post.id}
          sectionKey={template.key}
          label={template.label}
          initialContent={sectionsByKey.get(template.id)?.content_markdown ?? ''}
          photos={post.photos}
          clickToEdit={post.status !== 'published'}
          onPhotoClick={(photo) => openPhoto(photo.id)}
        />
      ))}
```

Change to render `PostCritiqueSection` specifically for `ai_notes`:

```tsx
      {templates?.map((template) =>
        template.key === 'ai_notes' ? (
          <PostCritiqueSection
            key={template.id}
            postId={post.id}
            sectionKey={template.key}
            label={template.label}
            initialContent={sectionsByKey.get(template.id)?.content_markdown ?? ''}
            photos={post.photos}
            clickToEdit={post.status !== 'published'}
            onPhotoClick={(photo) => openPhoto(photo.id)}
          />
        ) : (
          <SectionEditor
            key={template.id}
            postId={post.id}
            sectionKey={template.key}
            label={template.label}
            initialContent={sectionsByKey.get(template.id)?.content_markdown ?? ''}
            photos={post.photos}
            clickToEdit={post.status !== 'published'}
            onPhotoClick={(photo) => openPhoto(photo.id)}
          />
        ),
      )}
```

- [ ] **Step 3: Run the full frontend test suite**

From `frontend/`:
Run: `npm run test -- --run`
Expected: all tests pass, including every pre-existing file plus the two new ones from Task 7.

- [ ] **Step 4: Typecheck, lint, build**

Run: `npm run typecheck`
Expected: exits 0.

Run: `npm run lint`
Expected: exits 0 (aside from the pre-existing unrelated warning).

Run: `npm run build`
Expected: exits 0.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/PostEditor.tsx
git commit -m "Render ai_notes via PostCritiqueSection in the Post editor"
```

---

### Task 9: Run the migration against real data + manual verification

**Files:** none (data operation + verification only)

**Interfaces:**
- Consumes: everything from Tasks 1-8.

- [ ] **Step 1: Back up first**

From the repo root, per `docs/MOVING_TO_NEW_MACHINE.md`:
Run: `./scripts/backup.sh`
Expected: exits 0, writes a fresh dump to `backups/` — this is real critique content for 27+ posts, back it up before running anything that rewrites it.

- [ ] **Step 2: Apply Tasks 1-3's migrations and rebuild/redeploy `api`+`mcp`+`web`**

From `backend/`, against whichever DB this is actually being run on (dev or prod — confirm with the user which environment before running):
Run: `uv run alembic upgrade head`
Expected: applies both new migrations (Task 1's `critique_title` column) cleanly.

If running against the prod stack, rebuild and redeploy per `CLAUDE.md`'s documented loop:
Run: `docker compose -f infra/docker/docker-compose.prod.yml build api mcp web`
Run: `HTTP_PORT=8080 HTTPS_PORT=8443 docker compose -f infra/docker/docker-compose.prod.yml up -d api mcp web`
Expected: containers restart healthy, `alembic upgrade head` runs automatically as part of the `api` container's startup command (confirm via `docker logs photojournal-prod-api-1`).

- [ ] **Step 3: Dry run the migration script**

From `backend/` (or `docker compose -f infra/docker/docker-compose.prod.yml exec api uv run python scripts/migrate_critique_to_photos.py` if running inside the prod container against the prod DB):
Run: `uv run python scripts/migrate_critique_to_photos.py`
Expected: prints a report — N posts scanned, N photos would be updated, and any skipped/unparsed cases listed by post title and short_code.

- [ ] **Step 4: Review the dry-run report**

Read through the printed report, specifically:
- Does the "photos would be updated" count roughly match the number of `### CODE` headings you'd expect across existing posts?
- Are there any "skipped (short_code not attached to this post)" entries? If so, investigate each one manually (`get_post`/`GET /posts/{id}` for that post) before proceeding — this means a heading referenced a photo that isn't actually attached to the post it was written in, which is unexpected given the real data checked while designing this.
- Are there any "no parseable short_code" entries? Investigate similarly — this means a `### ` heading didn't contain a 4-character code at all.

If anything looks wrong, stop here and fix the parser (Task 4) rather than proceeding to `--apply`.

- [ ] **Step 5: Apply the migration**

Run: `uv run python scripts/migrate_critique_to_photos.py --apply`
Expected: prints the same report, then "Applied."

- [ ] **Step 6: Spot-check the result**

Pick 2-3 posts that had real critique content (e.g. the ones checked while designing this: the "Ari, Bangkok" post, the "Chinatown, Bangkok" post with its wrap-up section) and verify via the API:

Run: `curl -s -H "Host: photo-journal.test" http://localhost:8080/api/v1/posts/<post-id> | python3 -m json.tool`
Expected: the `ai_notes` section's `content_markdown` no longer contains any `### CODE` headings — just the intro (and wrap-up, for the Chinatown post).

Run: `curl -s -H "Host: photo-journal.test" http://localhost:8080/api/v1/photos/<short-code>`
Expected: `critique_markdown` and `critique_title` are populated with the text that used to be embedded in that post's section.

- [ ] **Step 7: Manually verify in the browser**

Open the Post editor for one of the spot-checked posts (`http://photo-journal.test:8080/posts/<post-id>`) and confirm:
1. The AI Notes section shows the intro paragraph, then each photo's write-up (with its `short_code — critique_title` heading and image), then the wrap-up — in that order.
2. Clicking a photo's write-up block navigates to that photo's detail page (`/photos/:id`), where the same critique text and title appear, editable there.
3. Clicking the AI Notes section's edit pencil opens a textarea containing only the intro/wrap-up text — not the per-photo write-ups.
4. Open that same photo's detail page directly and confirm the critique panel shows the migrated text.

- [ ] **Step 8: Verify the guardrail live**

Using whatever MCP client is configured (per `docs/MCP_SETUP.md`), attempt to call `update_post_section` on a post with a `### <attached-photo-code>` heading in the content. Confirm it's rejected with the expected error message, and that the same call with `critique_photo` instead succeeds.

- [ ] **Step 9: Update the Claude Project custom instructions**

This lives outside the repo (Claude Desktop/claude.ai project settings) — mirror the same `AGENTS.md` edits from Task 5 (Steps 2-5) into it manually, same as the last feature's instructions update.
