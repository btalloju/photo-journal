# Photo Critique Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a photo be critiqued, rated, and tagged directly from a dedicated full-page view, without requiring it to be attached to a Post.

**Architecture:** Add one nullable `critique_markdown` column to `Photo` (additive migration, same pattern as the existing `rating` column), extend the existing `PATCH /photos/{ref}` endpoint and `PhotoUpdate`/`PhotoRead` schemas to carry it, and add a new MCP tool `critique_photo` mirroring the existing `rate_photo`. On the frontend, replace the `Lightbox` modal with a new full-page route `/photos/:photoRef` that shows the `medium` derivative beside a collapsible critique panel (Markdown critique, tags, linked posts) and a numeric rating bar at the bottom.

**Tech Stack:** FastAPI + SQLAlchemy async + Alembic (backend), MCP Python SDK, React + TanStack Query + React Router + Tailwind v4 (frontend), pytest/testcontainers (backend tests), Vitest + RTL (frontend tests).

## Global Constraints

- Service-layer contract: every `core/services/*.py` function takes `AsyncSession` first, commits its own transaction, returns/accepts only `core/schemas.py` Pydantic models — never raw ORM objects (see `core/services/__init__.py`).
- REST routers and MCP tools must call the same shared service function — never duplicate business logic between them.
- `Photo.rating` is 0–10, one decimal place, enforced in Pydantic (`Field(ge=0, le=10)`), not a DB constraint — `critique_markdown` follows the same "validate at the Pydantic layer" convention (no DB-level constraint needed, since it's free text).
- The `medium` derivative (not `storage_path`/original) is the only safe choice for displaying a photo in an `<img>` tag — originals can be HEIC, which no browser except Safari can decode inline (see the `Lightbox.tsx` gotcha in `CLAUDE.md`). This applies to the new page's main photo area exactly as it did to the Lightbox.
- Frontend: `frontend/src/api/schema.d.ts` is generated (`uv run python scripts/dump_openapi.py` then `npm run generate:api` from `frontend/`) — never hand-edit it.
- Do not put a co-authored message in git commits (project convention, see `CLAUDE.md`).
- No new REST endpoints for rating/critique — both go through the existing `PATCH /photos/{photo_ref}` + `PhotoUpdate`.

---

### Task 1: Add `critique_markdown` to the Photo model + migration

**Files:**
- Modify: `backend/core/models.py:73-78`
- Create: `backend/migrations/versions/a896cfa261d3_add_photo_critique.py`

**Interfaces:**
- Produces: `Photo.critique_markdown: str | None` column, nullable, no default — later tasks (schemas, service) read/write this directly via the ORM attribute.

- [ ] **Step 1: Add the column to the model**

In `backend/core/models.py`, the `Photo` class currently has (lines 73-78):

```python
    # 0-10, one decimal place by convention (matches how ratings already read in
    # critique prose, e.g. "7.5/10") — enforced in PhotoUpdate/RatePhotoRequest,
    # not a DB constraint, consistent with how the rest of this table validates
    # at the Pydantic layer rather than in SQL. Settable by the MCP rate_photo
    # tool (Claude) or manually in the Lightbox.
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
```

Add a new column immediately after it:

```python
    # 0-10, one decimal place by convention (matches how ratings already read in
    # critique prose, e.g. "7.5/10") — enforced in PhotoUpdate/RatePhotoRequest,
    # not a DB constraint, consistent with how the rest of this table validates
    # at the Pydantic layer rather than in SQL. Settable by the MCP rate_photo
    # tool (Claude) or manually in the Lightbox.
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Freeform critique text for this photo, independent of any Post — lets a
    # photo be critiqued/rated/tagged without attaching it to a publication.
    # Settable by the MCP critique_photo tool or manually on the photo detail
    # page. Separate from Post section content (post_sections.content_markdown)
    # — this field never appears in a Post's AI Notes/My Notes.
    critique_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
```

`Text` is already imported at the top of `models.py` (used by `Post`/`PostSection`), so no new import is needed.

- [ ] **Step 2: Write the migration**

Create `backend/migrations/versions/a896cfa261d3_add_photo_critique.py`:

```python
"""add photo critique

Revision ID: a896cfa261d3
Revises: 16f901622f01
Create Date: 2026-08-02 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a896cfa261d3"
down_revision: str | Sequence[str] | None = "16f901622f01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Freeform text, nullable — see core/models.py::Photo.critique_markdown.
    op.add_column("photos", sa.Column("critique_markdown", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("photos", "critique_markdown")
```

- [ ] **Step 3: Verify the migration applies cleanly**

From `backend/`, with the dev DB running (`docker compose -f ../infra/docker/docker-compose.yml up -d db` if it isn't already):

Run: `uv run alembic upgrade head`
Expected: no errors, final log line shows `Running upgrade 16f901622f01 -> a896cfa261d3, add photo critique`.

Run: `uv run alembic downgrade -1 && uv run alembic upgrade head`
Expected: both commands succeed with no errors (proves `downgrade()` is correct too).

- [ ] **Step 4: Commit**

```bash
git add backend/core/models.py backend/migrations/versions/a896cfa261d3_add_photo_critique.py
git commit -m "Add critique_markdown column to Photo"
```

---

### Task 2: Photo schemas + service round-trip + REST test

**Files:**
- Modify: `backend/core/schemas.py:67-114`
- Test: `backend/tests/integration/test_photos.py`
- Test: `backend/tests/integration/test_api.py`

**Interfaces:**
- Consumes: `Photo.critique_markdown` (Task 1).
- Produces: `PhotoRead.critique_markdown: str | None = None` and `PhotoUpdate.critique_markdown: str | None = None` (both defaulted, so both generate as optional keys in the frontend types — see Step 3) — later tasks (MCP tool, frontend) read/write via these schema fields. `core/services/photos.py::update_photo` needs no code change: it already does `data.model_dump(exclude_unset=True)` and `setattr`s every present field generically.

- [ ] **Step 1: Write the failing service-level test**

In `backend/tests/integration/test_photos.py`, add after `test_update_photo_sets_rating` (currently ending at line 99):

```python
async def test_update_photo_sets_critique(db_session: AsyncSession) -> None:
    photo = await photos.create_photo(db_session, _photo_data(checksum_sha256="p" * 64))

    updated = await photos.update_photo(
        db_session, str(photo.id), PhotoUpdate(critique_markdown="A strong silhouette shot.")
    )
    assert updated.critique_markdown == "A strong silhouette shot."

    fetched = await photos.get_photo(db_session, str(photo.id))
    assert fetched.critique_markdown == "A strong silhouette shot."
```

- [ ] **Step 2: Run it to verify it fails**

From `backend/`:
Run: `uv run pytest tests/integration/test_photos.py::test_update_photo_sets_critique -v`
Expected: FAIL — `PhotoUpdate` has no field `critique_markdown` (pydantic `ValidationError` or `TypeError`).

- [ ] **Step 3: Add the fields to the schemas**

In `backend/core/schemas.py`, `PhotoRead` currently ends (lines 88-95):

```python
    rating: float | None
    short_code: str
    thumb_path: str | None
    medium_path: str | None
    lqip_base64: str | None
    imported_at: datetime
    created_at: datetime
    updated_at: datetime
```

Add `critique_markdown` after `rating` — **with an explicit `= None` default**, unlike `rating`. `enrich_photo`'s `PhotoRead.model_validate(photo)` will populate it from the real ORM attribute regardless of the schema default, but the default is what makes `openapi-typescript` emit this as an *optional* TS key (`critique_markdown?:`), matching how `original_local_path` (also defaulted) is typed. Without the default it would generate as a required key and break every existing frontend test fixture that builds a `PhotoRead` object without this field (e.g. `PhotoCard.test.tsx`'s `makePhoto()`):

```python
    rating: float | None
    critique_markdown: str | None = None
    short_code: str
    thumb_path: str | None
    medium_path: str | None
    lqip_base64: str | None
    imported_at: datetime
    created_at: datetime
    updated_at: datetime
```

`PhotoUpdate` currently is (lines 109-114):

```python
class PhotoUpdate(BaseModel):
    taken_at: datetime | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    # 0-10, one decimal place by convention — see core/models.py::Photo.rating.
    rating: float | None = Field(default=None, ge=0, le=10)
```

Add `critique_markdown`:

```python
class PhotoUpdate(BaseModel):
    taken_at: datetime | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    # 0-10, one decimal place by convention — see core/models.py::Photo.rating.
    rating: float | None = Field(default=None, ge=0, le=10)
    critique_markdown: str | None = None
```

- [ ] **Step 4: Run the test again to verify it passes**

Run: `uv run pytest tests/integration/test_photos.py::test_update_photo_sets_critique -v`
Expected: PASS

- [ ] **Step 5: Write the REST-level test**

In `backend/tests/integration/test_api.py`, add after `test_patch_photo_rejects_out_of_range_rating` (currently ending at line 85):

```python
async def test_patch_photo_sets_critique(client: AsyncClient) -> None:
    created = await _create_photo(client, "c1" + "0" * 62)

    resp = await client.patch(
        f"/api/v1/photos/{created['id']}", json={"critique_markdown": "Nice use of negative space."}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["critique_markdown"] == "Nice use of negative space."

    fetched = await client.get(f"/api/v1/photos/{created['id']}")
    assert fetched.json()["critique_markdown"] == "Nice use of negative space."
```

- [ ] **Step 6: Run the full backend test suite**

Run: `uv run pytest -q`
Expected: all tests pass, including the two new ones.

- [ ] **Step 7: Commit**

```bash
git add backend/core/schemas.py backend/tests/integration/test_photos.py backend/tests/integration/test_api.py
git commit -m "Add critique_markdown to PhotoRead/PhotoUpdate"
```

---

### Task 3: MCP `critique_photo` tool

**Files:**
- Modify: `backend/mcp_server/tools.py`
- Test: `backend/tests/mcp/test_tools.py`

**Interfaces:**
- Consumes: `photos.update_photo` (unchanged signature), `PhotoUpdate.critique_markdown` (Task 2), `_without_lqip` helper (already in `tools.py`).
- Produces: MCP tool named `critique_photo(photo_id_or_short_code: str, critique_markdown: str) -> dict[str, Any]`.

- [ ] **Step 1: Write the failing test**

In `backend/tests/mcp/test_tools.py`, update the expected tool-name set in `test_list_tools_matches_spec` (lines 29-49) to add `"critique_photo"` — insert it right after `"rate_photo"` for readability:

```python
    assert names == {
        "list_photos",
        "get_photo",
        "get_photo_image",
        "rate_photo",
        "critique_photo",
        "search_photos",
        "create_post",
        "get_post",
        "update_post",
        "update_post_section",
        "add_photos_to_post",
        "remove_photo_from_post",
        "add_tags",
        "remove_tags",
        "list_tags",
        "rename_tag",
        "delete_tag",
        "list_section_templates",
        "create_section_template",
        "search_posts",
    }
```

Then add a dedicated test, after `test_rate_photo_rejects_out_of_range` (ends at line 671):

```python
async def test_critique_photo() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/i.jpg",
                checksum_sha256="i" * 64,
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
                "critique_markdown": "Strong leading lines pulling the eye to the subject.",
            },
        )
        assert critiqued.isError is False
        assert (
            critiqued.structuredContent["critique_markdown"]
            == "Strong leading lines pulling the eye to the subject."
        )

        fetched = await client.call_tool(
            "get_photo", {"photo_id_or_short_code": photo.short_code}
        )
    assert (
        fetched.structuredContent["critique_markdown"]
        == "Strong leading lines pulling the eye to the subject."
    )
```

- [ ] **Step 2: Run it to verify it fails**

From `backend/`:
Run: `uv run pytest tests/mcp/test_tools.py::test_list_tools_matches_spec tests/mcp/test_tools.py::test_critique_photo -v`
Expected: both FAIL — `test_list_tools_matches_spec` because the actual tool set is missing `critique_photo`; `test_critique_photo` because no such tool exists (`isError` True / `call_tool` raises).

- [ ] **Step 3: Add the tool**

In `backend/mcp_server/tools.py`, insert immediately after the existing `rate_photo` tool (after line 149, before the blank line preceding `search_photos`):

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

- [ ] **Step 4: Run the tests again to verify they pass**

Run: `uv run pytest tests/mcp/test_tools.py -v`
Expected: all tests in the file PASS, including `test_list_tools_matches_spec` and `test_critique_photo`.

- [ ] **Step 5: Run the full backend suite + coverage gate**

Run: `uv run pytest --cov=core --cov=api --cov=mcp_server --cov-report=term-missing --cov-fail-under=80`
Expected: all tests pass, coverage stays at or above 80%.

Run: `uv run ruff check .`
Expected: no errors.

Run: `uv run mypy core api mcp_server`
Expected: no errors.

- [ ] **Step 6: Commit**

```bash
git add backend/mcp_server/tools.py backend/tests/mcp/test_tools.py
git commit -m "Add critique_photo MCP tool"
```

---

### Task 4: Update AGENTS.md for standalone photo critique

**Files:**
- Modify: `AGENTS.md`

**Interfaces:**
- Consumes: `critique_photo` tool name (Task 3) — this task is documentation-only, no code interfaces produced.

- [ ] **Step 1: Add `critique_photo` to the tools list**

In `AGENTS.md`, the `### Tools available` section currently reads (line 11):

```
`list_photos`, `get_photo`, `search_photos`, `create_post`, `get_post`, `update_post`, `update_post_section`, `add_photos_to_post`, `add_tags`, `list_section_templates`, `create_section_template`, `search_posts`, `get_photo_image`, `rate_photo`.
```

Change to:

```
`list_photos`, `get_photo`, `search_photos`, `create_post`, `get_post`, `update_post`, `update_post_section`, `add_photos_to_post`, `add_tags`, `list_section_templates`, `create_section_template`, `search_posts`, `get_photo_image`, `rate_photo`, `critique_photo`.
```

- [ ] **Step 2: Add a bullet describing it**

Immediately after the `rate_photo` bullet (line 15) in the same section, add:

```
- `critique_photo(photo_id_or_short_code, critique_markdown)` records a photo's critique directly on the photo — no Post required. Always replaces the whole field (no append mode); call `get_photo` first if you need to read what's there before overwriting it.
```

- [ ] **Step 3: Note the standalone-photo case in "Where feedback goes"**

The `### Where feedback goes` section currently ends with (line 60):

```
If My Notes has content, use it as context for whether the photo achieved the user's intent — but the critique should still stand on its own if My Notes is empty.
```

Add a new paragraph after it:

```

If the user just points you at a single photo (a short_code, id, or URL) with no mention of a post or publication, write the critique with `critique_photo` instead of `update_post_section` — same critique-writing rules below, just landing on the photo directly. If they later ask to add that photo to a post, the critique you already wrote stays on the photo; it doesn't move into the post's AI Notes automatically.
```

- [ ] **Step 4: Commit**

```bash
git add AGENTS.md
git commit -m "Document critique_photo in the MCP critique workflow instructions"
```

---

### Task 5: Regenerate OpenAPI schema and frontend types

**Files:**
- Modify (generated, do not hand-edit): `frontend/openapi.json`, `frontend/src/api/schema.d.ts`

**Interfaces:**
- Consumes: `PhotoRead`/`PhotoUpdate` with `critique_markdown` (Task 2).
- Produces: `components['schemas']['PhotoRead']['critique_markdown']` and `components['schemas']['PhotoUpdate']['critique_markdown']` (both `string | null`, optional key — matches the existing `original_local_path`/`rating` pattern for nullable-with-default fields) — later frontend tasks import these via `type PhotoRead = components['schemas']['PhotoRead']`.

- [ ] **Step 1: Dump the OpenAPI schema**

From `backend/`:
Run: `uv run python scripts/dump_openapi.py`
Expected: exits 0, writes `frontend/openapi.json`. This works with no live DB connection (the engine in `core/db.py` is lazily constructed) — no need for `docker compose up db` to be running for this step.

- [ ] **Step 2: Regenerate the TypeScript client types**

From `frontend/`:
Run: `npm run generate:api`
Expected: exits 0, rewrites `frontend/src/api/schema.d.ts`.

- [ ] **Step 3: Verify the new field appears**

Run: `grep -n "critique_markdown" src/api/schema.d.ts`
Expected: two matches — one under `PhotoRead`, one under `PhotoUpdate`, both typed `string | null` and marked optional (`critique_markdown?:`), matching how `original_local_path` is typed.

- [ ] **Step 4: Typecheck**

Run: `npm run typecheck`
Expected: exits 0 (no existing code references `critique_markdown` yet, so this just confirms the regenerated file itself is valid TS and nothing else broke).

- [ ] **Step 5: Commit**

```bash
git add frontend/openapi.json frontend/src/api/schema.d.ts
git commit -m "Regenerate OpenAPI schema and frontend types for critique_markdown"
```

---

### Task 6: Frontend hooks — extend `useUpdatePhoto`, add tag mutations

**Files:**
- Modify: `frontend/src/api/hooks/usePhotos.ts:98-115`
- Create: `frontend/src/api/hooks/useTags.ts`
- Create: `frontend/src/components/PhotoCritiquePanel.tsx`
- Test: `frontend/src/__tests__/PhotoCritiquePanel.test.tsx`

**Interfaces:**
- Consumes: `apiClient` (`@/api/client`), `PhotoRead`/`PhotoUpdate`/`AddTagsRequest` types (Task 5), `MarkdownRenderer` (`@/components/MarkdownRenderer`, existing, unchanged).
- Produces:
  - `useUpdatePhoto()` — mutate signature becomes `{ photoRef: string; rating?: number | null; critique_markdown?: string | null }` (was `{ photoRef: string; rating: number | null }`).
  - `useAddPhotoTags(photoRef: string)` — `mutate(tagNames: string[])`.
  - `useRemovePhotoTag(photoRef: string)` — `mutate(tagName: string)`.
  - `PhotoCritiquePanel` component — `{ photo: PhotoRead }` props. Consumed by Task 7's `PhotoDetail` page.

- [ ] **Step 1: Extend `useUpdatePhoto`**

In `frontend/src/api/hooks/usePhotos.ts`, replace the existing `useUpdatePhoto` (lines 98-115):

```typescript
export function useUpdatePhoto() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ photoRef, rating }: { photoRef: string; rating: number | null }) => {
      const { data, error } = await apiClient.PATCH('/api/v1/photos/{photo_ref}', {
        params: { path: { photo_ref: photoRef } },
        body: { rating },
      })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['photos'] })
      queryClient.invalidateQueries({ queryKey: ['photo'] })
      queryClient.invalidateQueries({ queryKey: ['post'] })
    },
  })
}
```

with:

```typescript
export function useUpdatePhoto() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({
      photoRef,
      rating,
      critique_markdown,
    }: {
      photoRef: string
      rating?: number | null
      critique_markdown?: string | null
    }) => {
      const body: { rating?: number | null; critique_markdown?: string | null } = {}
      if (rating !== undefined) body.rating = rating
      if (critique_markdown !== undefined) body.critique_markdown = critique_markdown
      const { data, error } = await apiClient.PATCH('/api/v1/photos/{photo_ref}', {
        params: { path: { photo_ref: photoRef } },
        body,
      })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['photos'] })
      queryClient.invalidateQueries({ queryKey: ['photo'] })
      queryClient.invalidateQueries({ queryKey: ['post'] })
    },
  })
}
```

- [ ] **Step 2: Create the tag mutation hooks**

Create `frontend/src/api/hooks/useTags.ts`:

```typescript
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { apiClient } from '@/api/client'

/** Adds one or more tags to a photo — used by the photo detail page's tag
 * editor. Invalidates both the single-photo query (so the panel's chip list
 * updates) and the Library's photo list (so grid filters like "untagged"
 * stay correct). */
export function useAddPhotoTags(photoRef: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (tagNames: string[]) => {
      const { data, error } = await apiClient.POST('/api/v1/photos/{photo_ref}/tags', {
        params: { path: { photo_ref: photoRef } },
        body: { tags: tagNames },
      })
      if (error) throw error
      return data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['photo', photoRef] })
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })
}

/** Unlinks one tag from a photo — the tag itself keeps existing globally,
 * this only removes it from this one photo (matches the backend's
 * remove_tags semantics, see core/services/tags.py). */
export function useRemovePhotoTag(photoRef: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (tagName: string) => {
      const { error } = await apiClient.DELETE('/api/v1/photos/{photo_ref}/tags/{tag_name}', {
        params: { path: { photo_ref: photoRef, tag_name: tagName } },
      })
      if (error) throw error
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['photo', photoRef] })
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })
}
```

- [ ] **Step 3: Write the failing test for `PhotoCritiquePanel`**

Create `frontend/src/__tests__/PhotoCritiquePanel.test.tsx`:

```tsx
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/api/client'
import { PhotoCritiquePanel } from '@/components/PhotoCritiquePanel'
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
  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>)
}

describe('PhotoCritiquePanel', () => {
  it('shows placeholder text when there is no critique yet', () => {
    renderWithClient(<PhotoCritiquePanel photo={makePhoto()} />)
    expect(screen.getByText('Click to write a critique…')).toBeInTheDocument()
  })

  it('renders existing critique markdown', () => {
    renderWithClient(
      <PhotoCritiquePanel photo={makePhoto({ critique_markdown: 'Strong **contrast**.' })} />,
    )
    expect(screen.getByText('contrast.')).toBeInTheDocument()
  })

  it('saves critique text on blur when changed', async () => {
    const patchSpy = vi.spyOn(apiClient, 'PATCH').mockResolvedValue({
      data: makePhoto({ critique_markdown: 'Updated critique' }),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.PATCH>>)

    renderWithClient(<PhotoCritiquePanel photo={makePhoto({ critique_markdown: 'Old' })} />)

    await userEvent.click(screen.getByText('Old'))
    const textarea = screen.getByRole('textbox', { name: /critique/i })
    await userEvent.clear(textarea)
    await userEvent.type(textarea, 'Updated critique')
    await userEvent.tab()

    expect(patchSpy).toHaveBeenCalledWith(
      '/api/v1/photos/{photo_ref}',
      expect.objectContaining({
        params: { path: { photo_ref: '11111111-1111-1111-1111-111111111111' } },
        body: { critique_markdown: 'Updated critique' },
      }),
    )
  })

  it('renders existing tags and removes one on click', async () => {
    const deleteSpy = vi.spyOn(apiClient, 'DELETE').mockResolvedValue({
      data: undefined,
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.DELETE>>)

    renderWithClient(<PhotoCritiquePanel photo={makePhoto({ tags: ['sunset', 'silhouette'] })} />)

    expect(screen.getByText('#sunset')).toBeInTheDocument()
    await userEvent.click(screen.getByLabelText('Remove sunset'))

    expect(deleteSpy).toHaveBeenCalledWith(
      '/api/v1/photos/{photo_ref}/tags/{tag_name}',
      expect.objectContaining({
        params: { path: { photo_ref: '11111111-1111-1111-1111-111111111111', tag_name: 'sunset' } },
      }),
    )
  })

  it('adds a tag on enter', async () => {
    const postSpy = vi.spyOn(apiClient, 'POST').mockResolvedValue({
      data: [],
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.POST>>)

    renderWithClient(<PhotoCritiquePanel photo={makePhoto()} />)

    const input = screen.getByPlaceholderText('Add a tag…')
    await userEvent.type(input, 'backlit{enter}')

    expect(postSpy).toHaveBeenCalledWith(
      '/api/v1/photos/{photo_ref}/tags',
      expect.objectContaining({
        params: { path: { photo_ref: '11111111-1111-1111-1111-111111111111' } },
        body: { tags: ['backlit'] },
      }),
    )
  })

  it('renders linked posts as links', () => {
    renderWithClient(
      <PhotoCritiquePanel
        photo={makePhoto({ posts: [{ id: 'p1', title: 'Golden Hour' }] })}
      />,
    )
    expect(screen.getByRole('link', { name: 'Golden Hour' })).toHaveAttribute(
      'href',
      '/posts/p1',
    )
  })
})
```

- [ ] **Step 4: Run it to verify it fails**

From `frontend/`:
Run: `npm run test -- --run src/__tests__/PhotoCritiquePanel.test.tsx`
Expected: FAIL — `Cannot find module '@/components/PhotoCritiquePanel'` (file doesn't exist yet).

- [ ] **Step 5: Implement `PhotoCritiquePanel`**

Create `frontend/src/components/PhotoCritiquePanel.tsx`:

```tsx
import { X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { useAddPhotoTags, useRemovePhotoTag } from '@/api/hooks/useTags'
import { useUpdatePhoto } from '@/api/hooks/usePhotos'
import { MarkdownRenderer } from '@/components/MarkdownRenderer'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

/** Edit-in-place critique text, mirroring SectionEditor's interaction pattern
 * (click to edit, save on blur) but bound to Photo.critique_markdown via
 * useUpdatePhoto rather than a Post section. */
function CritiqueEditor({ photo }: { photo: PhotoRead }) {
  const initial = photo.critique_markdown ?? ''
  const [content, setContent] = useState(initial)
  const [editing, setEditing] = useState(false)
  const [syncedContent, setSyncedContent] = useState(initial)
  const updatePhoto = useUpdatePhoto()

  if (initial !== syncedContent) {
    setSyncedContent(initial)
    setContent(initial)
  }

  const save = () => {
    setEditing(false)
    if (content === initial) return
    updatePhoto.mutate({ photoRef: photo.id, critique_markdown: content })
  }

  if (editing) {
    return (
      <textarea
        autoFocus
        rows={10}
        aria-label="Critique"
        value={content}
        onChange={(event) => setContent(event.target.value)}
        onBlur={save}
        className="prose-section -m-3 w-[calc(100%+1.5rem)] resize-y rounded-lg border border-border bg-transparent p-3 outline-none focus:border-accent"
      />
    )
  }

  if (content) {
    return (
      <div
        role="button"
        tabIndex={0}
        onClick={() => setEditing(true)}
        onKeyDown={(event) => event.key === 'Enter' && setEditing(true)}
        className="-m-3 cursor-text rounded-lg p-3 transition-colors hover:bg-muted/40"
      >
        <MarkdownRenderer content={content} />
      </div>
    )
  }

  return (
    <button
      type="button"
      onClick={() => setEditing(true)}
      className="prose-section -m-3 block rounded-lg p-3 text-left italic text-muted-foreground transition-colors hover:bg-muted/40"
    >
      Click to write a critique…
    </button>
  )
}

function TagEditor({ photo }: { photo: PhotoRead }) {
  const [value, setValue] = useState('')
  const addTags = useAddPhotoTags(photo.id)
  const removeTag = useRemovePhotoTag(photo.id)

  const submit = () => {
    const trimmed = value.trim()
    if (!trimmed) return
    addTags.mutate([trimmed], { onSuccess: () => setValue('') })
  }

  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-1.5">
        {photo.tags.map((tag) => (
          <span
            key={tag}
            className="inline-flex items-center gap-1 rounded-full border border-border bg-secondary px-2.5 py-0.5 font-sans text-[0.6875rem] font-medium uppercase tracking-wide text-muted-foreground"
          >
            #{tag}
            <button
              type="button"
              aria-label={`Remove ${tag}`}
              onClick={() => removeTag.mutate(tag)}
              className="text-muted-foreground/70 hover:text-foreground"
            >
              <X className="size-3" />
            </button>
          </span>
        ))}
      </div>
      <input
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault()
            submit()
          }
        }}
        placeholder="Add a tag…"
        className="w-full rounded-md border border-border bg-transparent px-2.5 py-1.5 font-sans text-xs outline-none focus:border-accent"
      />
    </div>
  )
}

export function PhotoCritiquePanel({ photo }: { photo: PhotoRead }) {
  return (
    <div className="flex flex-col gap-8 p-6">
      <section>
        <h3 className="eyebrow mb-3">Critique</h3>
        <CritiqueEditor photo={photo} />
      </section>

      <section>
        <h3 className="eyebrow mb-3">Tags</h3>
        <TagEditor photo={photo} />
      </section>

      {photo.posts.length > 0 ? (
        <section>
          <h3 className="eyebrow mb-3">In posts</h3>
          <div className="flex flex-col gap-1.5">
            {photo.posts.map((post) => (
              <Link
                key={post.id}
                to={`/posts/${post.id}`}
                className="font-sans text-sm text-accent hover:underline"
              >
                {post.title}
              </Link>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  )
}
```

- [ ] **Step 6: Run the test again to verify it passes**

Run: `npm run test -- --run src/__tests__/PhotoCritiquePanel.test.tsx`
Expected: all 6 tests PASS.

- [ ] **Step 7: Typecheck and lint**

Run: `npm run typecheck`
Expected: exits 0.

Run: `npm run lint`
Expected: exits 0.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/api/hooks/usePhotos.ts frontend/src/api/hooks/useTags.ts frontend/src/components/PhotoCritiquePanel.tsx frontend/src/__tests__/PhotoCritiquePanel.test.tsx
git commit -m "Add PhotoCritiquePanel with editable critique and tags"
```

---

### Task 7: `PhotoDetail` page

**Files:**
- Create: `frontend/src/pages/PhotoDetail.tsx`
- Test: `frontend/src/__tests__/PhotoDetail.test.tsx`

**Interfaces:**
- Consumes: `usePhoto`, `useUpdatePhoto`, `useDeletePhoto` (`@/api/hooks/usePhotos`, existing), `PhotoCritiquePanel` (Task 6), `mediaUrl` (`@/lib/media`, existing).
- Produces: `PhotoDetail` component, no props — reads `photoRef` from the URL param and an optional `{ photoIds: string[] }` from `location.state`. Consumed by Task 8's router wiring.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/__tests__/PhotoDetail.test.tsx`:

```tsx
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/api/client'
import { PhotoDetail } from '@/pages/PhotoDetail'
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
    rating: 7.5,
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

function renderAt(path: string, state?: { photoIds: string[] }) {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  })
  const entry = state ? { pathname: path, state } : path
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[entry]}>
        <Routes>
          <Route path="/photos/:photoRef" element={<PhotoDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('PhotoDetail', () => {
  it('shows the photo, short_code, and rating', async () => {
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: makePhoto(),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.GET>>)

    renderAt('/photos/A1B2')

    expect(await screen.findByText('A1B2')).toBeInTheDocument()
    expect(screen.getByRole('spinbutton', { name: /rating/i })).toHaveValue(7.5)
    expect(screen.getByRole('img')).toHaveAttribute('src', expect.stringContaining('abc_medium.jpg'))
  })

  it('shows no prev/next chevrons without a photoIds list', async () => {
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: makePhoto(),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.GET>>)

    renderAt('/photos/A1B2')

    await screen.findByText('A1B2')
    expect(screen.queryByLabelText('Previous photo')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Next photo')).not.toBeInTheDocument()
  })

  it('shows a next chevron when photoIds places this photo first', async () => {
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: makePhoto({ id: 'p1' }),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.GET>>)

    renderAt('/photos/p1', { photoIds: ['p1', 'p2'] })

    await screen.findByText('A1B2')
    expect(screen.queryByLabelText('Previous photo')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Next photo')).toBeInTheDocument()
  })

  it('updates rating on blur', async () => {
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: makePhoto(),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.GET>>)
    const patchSpy = vi.spyOn(apiClient, 'PATCH').mockResolvedValue({
      data: makePhoto({ rating: 9 }),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.PATCH>>)

    renderAt('/photos/A1B2')
    await screen.findByText('A1B2')

    const ratingInput = screen.getByRole('spinbutton', { name: /rating/i })
    await userEvent.clear(ratingInput)
    await userEvent.type(ratingInput, '9')
    await userEvent.tab()

    expect(patchSpy).toHaveBeenCalledWith(
      '/api/v1/photos/{photo_ref}',
      expect.objectContaining({
        params: { path: { photo_ref: '11111111-1111-1111-1111-111111111111' } },
        body: { rating: 9 },
      }),
    )
  })

  it('collapses the critique panel, hiding its content', async () => {
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: makePhoto({ critique_markdown: 'Some critique text' }),
      error: undefined,
      response: new Response(),
    } as Awaited<ReturnType<typeof apiClient.GET>>)

    renderAt('/photos/A1B2')
    await screen.findByText('Some critique text')

    await userEvent.click(screen.getByLabelText('Hide critique panel'))
    expect(screen.queryByText('Some critique text')).not.toBeInTheDocument()

    await userEvent.click(screen.getByLabelText('Show critique panel'))
    expect(await screen.findByText('Some critique text')).toBeInTheDocument()
  })
})
```

- [ ] **Step 2: Run it to verify it fails**

From `frontend/`:
Run: `npm run test -- --run src/__tests__/PhotoDetail.test.tsx`
Expected: FAIL — `Cannot find module '@/pages/PhotoDetail'`.

- [ ] **Step 3: Implement `PhotoDetail`**

Create `frontend/src/pages/PhotoDetail.tsx`:

```tsx
import { Check, ChevronLeft, ChevronRight, Copy, Download, PanelRightClose, PanelRightOpen, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'

import { useDeletePhoto, usePhoto, useUpdatePhoto } from '@/api/hooks/usePhotos'
import { PhotoCritiquePanel } from '@/components/PhotoCritiquePanel'
import { mediaUrl } from '@/lib/media'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

function DeletePhotoButton({ photo, onDeleted }: { photo: PhotoRead; onDeleted: () => void }) {
  const [confirming, setConfirming] = useState(false)
  const deletePhoto = useDeletePhoto()

  if (confirming) {
    return (
      <div className="flex items-center gap-2">
        <span className="font-sans text-xs text-muted-foreground">Delete permanently?</span>
        <button
          type="button"
          disabled={deletePhoto.isPending}
          onClick={() => deletePhoto.mutate(photo.id, { onSuccess: onDeleted })}
          className="rounded-full bg-destructive px-3 py-1.5 font-sans text-xs text-white transition-colors hover:bg-destructive/80"
        >
          {deletePhoto.isPending ? 'Deleting…' : 'Delete permanently'}
        </button>
        <button
          type="button"
          onClick={() => setConfirming(false)}
          className="rounded-full border border-border px-3 py-1.5 font-sans text-xs text-muted-foreground transition-colors hover:text-foreground"
        >
          Cancel
        </button>
      </div>
    )
  }

  return (
    <button
      type="button"
      onClick={() => setConfirming(true)}
      className="flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 font-sans text-xs text-muted-foreground transition-colors hover:border-destructive hover:text-destructive"
    >
      <Trash2 className="size-3.5" />
      Delete
    </button>
  )
}

/** Copies the original file's host-machine path — same mechanism and same
 * "select the visible text" fallback as Lightbox.tsx's CopyPathControl (see
 * that component's comment for why a plain execCommand/clipboard call alone
 * isn't reliable enough here), just restyled for a light page background
 * instead of a black overlay. */
function CopyPathButton({ path }: { path: string }) {
  const [copied, setCopied] = useState(false)
  const [open, setOpen] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const markCopied = () => {
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  const handleClick = () => {
    setOpen(true)
    const el = inputRef.current
    if (el) {
      el.focus()
      el.select()
    }
    if (navigator.clipboard) {
      navigator.clipboard.writeText(path).then(markCopied, () => {
        if (document.execCommand('copy')) markCopied()
      })
    } else if (document.execCommand('copy')) {
      markCopied()
    }
  }

  return (
    <div className="relative">
      <div
        className={`absolute right-0 top-full z-10 mt-2 w-80 max-w-[70vw] rounded-lg border border-border bg-background p-2 shadow-xl transition-opacity ${open ? 'opacity-100' : 'pointer-events-none opacity-0'}`}
      >
        <input
          ref={inputRef}
          readOnly
          value={path}
          onClick={(event) => event.currentTarget.select()}
          className="w-full rounded bg-muted px-2 py-1.5 font-mono text-[11px] text-foreground outline-none"
        />
        <p className="mt-1.5 font-sans text-[11px] text-muted-foreground">
          {copied ? 'Copied — or select the text above and Cmd/Ctrl+C.' : 'Select the text above and Cmd/Ctrl+C.'}
        </p>
      </div>
      <button
        type="button"
        title={path}
        onClick={handleClick}
        className="flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 font-sans text-xs text-muted-foreground transition-colors hover:text-foreground"
      >
        {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
        {copied ? 'Copied path' : 'Copy file path'}
      </button>
    </div>
  )
}

function RatingBar({ photo }: { photo: PhotoRead }) {
  const updatePhoto = useUpdatePhoto()
  const initial = photo.rating != null ? String(photo.rating) : ''
  const [value, setValue] = useState(initial)
  const [syncedValue, setSyncedValue] = useState(initial)

  if (initial !== syncedValue) {
    setSyncedValue(initial)
    setValue(initial)
  }

  const commit = () => {
    const trimmed = value.trim()
    const parsed = trimmed === '' ? null : Number(trimmed)
    if (parsed != null && (Number.isNaN(parsed) || parsed < 0 || parsed > 10)) {
      setValue(initial)
      return
    }
    if (parsed === photo.rating) return
    updatePhoto.mutate({ photoRef: photo.id, rating: parsed })
  }

  return (
    <div className="flex items-center gap-2">
      <label htmlFor="photo-rating" className="font-sans text-xs uppercase tracking-wide text-muted-foreground">
        Rating
      </label>
      <input
        id="photo-rating"
        type="number"
        min={0}
        max={10}
        step={0.5}
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onBlur={commit}
        className="w-16 rounded-md border border-border bg-transparent px-2 py-1 text-right font-sans text-sm outline-none focus:border-accent"
      />
      <span className="font-sans text-sm text-muted-foreground">/10</span>
    </div>
  )
}

export function PhotoDetail() {
  const { photoRef } = useParams<{ photoRef: string }>()
  const location = useLocation()
  const navigate = useNavigate()
  const { data: photo, isLoading } = usePhoto(photoRef)
  const [collapsed, setCollapsed] = useState(false)

  const photoIds = (location.state as { photoIds?: string[] } | null)?.photoIds ?? null
  const currentIndex = photoIds && photoRef ? photoIds.indexOf(photoRef) : -1
  const prevId = photoIds && currentIndex > 0 ? photoIds[currentIndex - 1] : null
  const nextId =
    photoIds && currentIndex >= 0 && currentIndex < photoIds.length - 1
      ? photoIds[currentIndex + 1]
      : null

  const goTo = (id: string | null) => {
    if (!id) return
    navigate(`/photos/${id}`, { state: photoIds ? { photoIds } : undefined })
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'ArrowRight') goTo(nextId)
      if (event.key === 'ArrowLeft') goTo(prevId)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prevId, nextId])

  if (isLoading) {
    return (
      <p className="mx-auto max-w-6xl px-6 py-10 font-sans text-sm text-muted-foreground">Loading…</p>
    )
  }
  if (!photo) {
    return (
      <p className="mx-auto max-w-6xl px-6 py-10 font-sans text-sm text-muted-foreground">
        Photo not found.
      </p>
    )
  }

  return (
    <div className="flex h-[calc(100vh-65px)] flex-col">
      <header className="flex items-center justify-between gap-3 border-b border-border px-6 py-3">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => navigate(-1)}
            className="font-sans text-sm text-muted-foreground transition-colors hover:text-foreground"
          >
            ← Back
          </button>
          <span className="font-sans text-xs font-semibold uppercase tracking-wide text-foreground/70">
            {photo.short_code}
          </span>
        </div>
        <div className="flex items-center gap-2">
          {photo.original_local_path ? <CopyPathButton path={photo.original_local_path} /> : null}
          {photo.storage_path ? (
            <a
              href={mediaUrl(photo.storage_path)}
              download
              className="flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 font-sans text-xs text-muted-foreground transition-colors hover:text-foreground"
            >
              <Download className="size-3.5" />
              Download original
            </a>
          ) : null}
          <DeletePhotoButton photo={photo} onDeleted={() => navigate('/')} />
          <button
            type="button"
            onClick={() => setCollapsed((value) => !value)}
            aria-label={collapsed ? 'Show critique panel' : 'Hide critique panel'}
            className="rounded-full border border-border p-1.5 text-muted-foreground transition-colors hover:text-foreground"
          >
            {collapsed ? <PanelRightOpen className="size-4" /> : <PanelRightClose className="size-4" />}
          </button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <div className="relative flex flex-1 items-center justify-center bg-secondary/20 p-6">
          {prevId ? (
            <button
              type="button"
              aria-label="Previous photo"
              onClick={() => goTo(prevId)}
              className="absolute left-4 top-1/2 -translate-y-1/2 rounded-full p-2 text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
            >
              <ChevronLeft className="size-6" />
            </button>
          ) : null}
          {photo.medium_path ? (
            <img
              src={mediaUrl(photo.medium_path)}
              alt=""
              style={{ aspectRatio: `${photo.width} / ${photo.height}` }}
              className="max-h-full max-w-full object-contain"
            />
          ) : null}
          {nextId ? (
            <button
              type="button"
              aria-label="Next photo"
              onClick={() => goTo(nextId)}
              className="absolute right-4 top-1/2 -translate-y-1/2 rounded-full p-2 text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
            >
              <ChevronRight className="size-6" />
            </button>
          ) : null}
        </div>

        {!collapsed ? (
          <aside className="w-96 shrink-0 overflow-y-auto border-l border-border">
            <PhotoCritiquePanel photo={photo} />
          </aside>
        ) : null}
      </div>

      <footer className="border-t border-border px-6 py-3">
        <RatingBar photo={photo} />
      </footer>
    </div>
  )
}
```

- [ ] **Step 4: Run the test again to verify it passes**

Run: `npm run test -- --run src/__tests__/PhotoDetail.test.tsx`
Expected: all 5 tests PASS.

- [ ] **Step 5: Typecheck and lint**

Run: `npm run typecheck`
Expected: exits 0.

Run: `npm run lint`
Expected: exits 0.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/pages/PhotoDetail.tsx frontend/src/__tests__/PhotoDetail.test.tsx
git commit -m "Add PhotoDetail page"
```

---

### Task 8: Wire up routing, replace Lightbox everywhere, delete it

**Files:**
- Modify: `frontend/src/App.tsx:1-63`
- Modify: `frontend/src/pages/Library.tsx`
- Modify: `frontend/src/pages/PostEditor.tsx`
- Delete: `frontend/src/components/Lightbox.tsx`

**Interfaces:**
- Consumes: `PhotoDetail` (Task 7).
- Produces: route `/photos/:photoRef` registered in the app router. No further consumers — this is the last task touching frontend code.

- [ ] **Step 1: Add the route**

In `frontend/src/App.tsx`, add the import (after the existing page imports, line 5-8):

```tsx
import { Library } from '@/pages/Library'
import { PhotoDetail } from '@/pages/PhotoDetail'
import { PostEditor } from '@/pages/PostEditor'
import { Search } from '@/pages/Search'
import { Settings } from '@/pages/Settings'
```

And add the route (inside `<Routes>`, currently lines 49-54):

```tsx
            <Routes>
              <Route path="/" element={<Library />} />
              <Route path="/photos/:photoRef" element={<PhotoDetail />} />
              <Route path="/posts/:postId" element={<PostEditor />} />
              <Route path="/search" element={<Search />} />
              <Route path="/settings" element={<Settings />} />
            </Routes>
```

- [ ] **Step 2: Update `Library.tsx` to navigate instead of opening the Lightbox**

In `frontend/src/pages/Library.tsx`:

Remove the `Lightbox` import (line 8: `import { Lightbox } from '@/components/Lightbox'`).

Add `useNavigate` to the `react-router-dom` import (line 4, currently `import { Link } from 'react-router-dom'`):

```tsx
import { Link, useNavigate } from 'react-router-dom'
```

In `PhotosView` (the component currently holding `openIndex` state at line 194 and the `<Lightbox ... />` at line 358), remove the `openIndex` state and the `<Lightbox>` element, and add navigation. Specifically:

Remove line 194: `const [openIndex, setOpenIndex] = useState<number | null>(null)`

Add, near the top of `PhotosView` (after the existing hooks):

```tsx
  const navigate = useNavigate()
```

Change the `PhotoCard`'s `onClick` (currently lines 337-346):

```tsx
          {photos.map((photo, i) => (
            <PhotoCard
              key={photo.id}
              photo={photo}
              selected={selectMode ? selectedIds.has(photo.id) : undefined}
              onClick={(event) =>
                selectMode ? handlePhotoClick(photo, i, event) : setOpenIndex(i)
              }
            />
          ))}
```

to:

```tsx
          {photos.map((photo, i) => (
            <PhotoCard
              key={photo.id}
              photo={photo}
              selected={selectMode ? selectedIds.has(photo.id) : undefined}
              onClick={(event) =>
                selectMode
                  ? handlePhotoClick(photo, i, event)
                  : navigate(`/photos/${photo.id}`, {
                      state: { photoIds: photos.map((p) => p.id) },
                    })
              }
            />
          ))}
```

Remove the `<Lightbox photos={photos ?? []} openIndex={openIndex} onOpenChange={setOpenIndex} />` line (line 358) entirely — it's no longer needed since the grid navigates to `/photos/:id` directly.

- [ ] **Step 3: Update `PostEditor.tsx` to navigate instead of opening the Lightbox**

In `frontend/src/pages/PostEditor.tsx`:

Replace the imports (lines 1-11):

```tsx
import { useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import { useUploadPhoto } from '@/api/hooks/usePhotos'
import { useAddPhotosToPost, usePost, useUpdatePost } from '@/api/hooks/usePosts'
import { useSectionTemplates } from '@/api/hooks/useSectionTemplates'
import { PhotoCard } from '@/components/PhotoCard'
import { SectionEditor } from '@/components/SectionEditor'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
```

In the component body, replace `openIndex` state and add `navigate`. Currently (lines 13-23):

```tsx
export function PostEditor() {
  const { postId } = useParams<{ postId: string }>()
  const { data: post, isLoading } = usePost(postId)
  const { data: templates } = useSectionTemplates()
  const addPhotos = useAddPhotosToPost(postId ?? '')
  const updatePost = useUpdatePost(postId ?? '')
  const uploadPhoto = useUploadPhoto()
  const [newPhotoRef, setNewPhotoRef] = useState('')
  const [openIndex, setOpenIndex] = useState<number | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
```

Becomes:

```tsx
export function PostEditor() {
  const { postId } = useParams<{ postId: string }>()
  const navigate = useNavigate()
  const { data: post, isLoading } = usePost(postId)
  const { data: templates } = useSectionTemplates()
  const addPhotos = useAddPhotosToPost(postId ?? '')
  const updatePost = useUpdatePost(postId ?? '')
  const uploadPhoto = useUploadPhoto()
  const [newPhotoRef, setNewPhotoRef] = useState('')
  const [uploadError, setUploadError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
```

After `post` is confirmed non-null (after the `if (!post)` guard, before `postDate` is computed), add a small helper used by both the grid and the section editor's photo click:

```tsx
  const openPhoto = (photoId: string) => {
    navigate(`/photos/${photoId}`, { state: { photoIds: post.photos.map((p) => p.id) } })
  }
```

Change the photo grid's `onClick` (currently lines 85-96):

```tsx
      {post.photos.length > 0 ? (
        <div className="mb-12 grid grid-cols-2 gap-3 sm:grid-cols-3">
          {post.photos.map((photo, i) => (
            <PhotoCard
              key={photo.id}
              photo={photo}
              onClick={() => setOpenIndex(i)}
              derivative="medium"
            />
          ))}
        </div>
      ) : null}
```

to:

```tsx
      {post.photos.length > 0 ? (
        <div className="mb-12 grid grid-cols-2 gap-3 sm:grid-cols-3">
          {post.photos.map((photo) => (
            <PhotoCard
              key={photo.id}
              photo={photo}
              onClick={() => openPhoto(photo.id)}
              derivative="medium"
            />
          ))}
        </div>
      ) : null}
```

Change `SectionEditor`'s `onPhotoClick` (currently lines 144-147):

```tsx
          onPhotoClick={(photo) => {
            const index = post.photos.findIndex((p) => p.id === photo.id)
            if (index >= 0) setOpenIndex(index)
          }}
```

to:

```tsx
          onPhotoClick={(photo) => openPhoto(photo.id)}
```

Remove the `<Lightbox photos={post.photos} openIndex={openIndex} onOpenChange={setOpenIndex} />` line (line 151) entirely.

- [ ] **Step 4: Delete `Lightbox.tsx`**

```bash
rm frontend/src/components/Lightbox.tsx
```

- [ ] **Step 5: Verify nothing else references it**

Run: `grep -rn "Lightbox" frontend/src`
Expected: no matches.

- [ ] **Step 6: Run the full frontend test suite**

From `frontend/`:
Run: `npm run test -- --run`
Expected: all tests pass (including the pre-existing `App.test.tsx`, `PhotoCard.test.tsx`, `SectionEditor.test.tsx`, `TagChip.test.tsx`, plus the two new files from Tasks 6-7).

- [ ] **Step 7: Typecheck, lint, build**

Run: `npm run typecheck`
Expected: exits 0.

Run: `npm run lint`
Expected: exits 0.

Run: `npm run build`
Expected: exits 0, production build succeeds.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/App.tsx frontend/src/pages/Library.tsx frontend/src/pages/PostEditor.tsx
git rm frontend/src/components/Lightbox.tsx
git commit -m "Replace Lightbox modal with the /photos/:photoRef detail page"
```

---

### Task 9: Manual end-to-end verification

**Files:** none (verification only, no code changes expected)

**Interfaces:**
- Consumes: everything from Tasks 1-8.

- [ ] **Step 1: Start the dev stack**

From the repo root:
Run: `docker compose -f infra/docker/docker-compose.yml up -d db`

From `backend/`:
Run: `uv run alembic upgrade head`
Run (in background/new terminal): `uv run uvicorn api.main:app --reload`

From `frontend/`:
Run (in background/new terminal): `npm run dev`

- [ ] **Step 2: Manually verify the golden path in a browser**

1. Open the Library page, click a photo → confirm it navigates to `/photos/:id` (URL changes, full page reload does not occur — it's client-side routing) and shows the photo large, with the critique panel open beside it.
2. Click into the critique area, type some text, click elsewhere (blur) → confirm it saves (reload the page, confirm the text is still there).
3. Type a tag name and press Enter → confirm the tag chip appears; click its × → confirm it disappears. Reload → confirm the removal persisted (tag list from the earlier `list_tags`/`GET /tags` still has the tag globally, just unlinked from this photo).
4. Set a rating (e.g. type `8.5` into the rating field, tab away) → confirm it saves and reload shows `8.5`.
5. Click the panel collapse toggle → confirm the critique panel disappears and the photo grows to fill the freed space, still fully visible (not cropped) and not upscaled blurrily. Click it again → panel reopens.
6. From the Library grid (not a single photo), verify prev/next chevrons appear and arrow keys move between photos, updating the URL each time.
7. Navigate directly to a photo's URL by pasting it into a fresh tab (no `photoIds` state) → confirm no prev/next chevrons appear (single-photo fallback).
8. From a Post's photo strip (`PostEditor`), click a photo → confirm it also navigates to the same detail page, with prev/next scoped to that post's photos.
9. Confirm the delete button still works (with the inline confirm step) and the download-original / copy-path controls still work, matching their old Lightbox behavior.

- [ ] **Step 3: Confirm via MCP**

Using whatever MCP client is configured (Claude Desktop or Codex per `docs/MCP_SETUP.md`), call `critique_photo` on a test photo's short_code, then reload that photo's detail page in the browser and confirm the critique text appears there (proving the MCP write path and the UI read path hit the same field).

- [ ] **Step 4: Clean up any test data created during manual verification**

Delete any throwaway photos/tags created purely for this verification pass (via the UI's delete button, or `DELETE /api/v1/photos/{id}` / `DELETE /api/v1/tags/{name}`) — don't leave synthetic data in the library.

---

## Self-Review Notes

- **Spec coverage:** data model (Task 1), REST (Task 2), MCP (Task 3), AGENTS.md (Task 4), codegen (Task 5), hooks + tag editing (Task 6), page layout/rating/collapse/prev-next (Task 7), Lightbox removal + routing (Task 8), manual verification (Task 9) — every section of the design spec has a task.
- **Medium vs original derivative:** corrected mid-planning (see the spec's own amendment) — the page uses `medium_path`, not `storage_path`, matching the Lightbox's existing HEIC-safe pattern. `Task 7`'s code and `Global Constraints` both reflect this.
- **Type consistency:** `useUpdatePhoto`'s mutate shape (`{ photoRef, rating?, critique_markdown? }`) is defined once in Task 6 and used identically in Task 6's `CritiqueEditor` and Task 7's `RatingBar`. `PhotoCritiquePanel`'s only prop (`{ photo: PhotoRead }`) is defined in Task 6 and consumed unchanged in Task 7.
- **Caught during review:** Task 2 originally declared `PhotoRead.critique_markdown` with no default, mirroring `rating`. Since `rating` has no default, it generates as a *required* TS key — copying that for `critique_markdown` would have made every pre-existing `makePhoto()` test fixture (e.g. `PhotoCard.test.tsx`, untouched by this plan) fail to typecheck the moment `schema.d.ts` regenerated in Task 5. Fixed by giving `critique_markdown` an explicit `= None` default (matching `original_local_path`'s pattern instead), which keeps it optional in TS without changing runtime behavior (`model_validate(photo)` still always populates it from the real ORM attribute).
