# Photo critique page — design spec

Date: 2026-08-02

## Problem

Today, critiquing, rating, or tagging a photo requires attaching it to a Post first — critique text only exists as Markdown inside a Post's sections, and there's no dedicated view for a single photo beyond the Lightbox modal (which only shows tags/rating/delete/download, no critique). Users want to critique, rate, and tag a photo standalone, without the overhead of creating a publication around it. Clicking a photo in the Library should open a dedicated page: a large photo preview, a collapsible critique panel beside it, and a rating control at the bottom.

## Non-goals

- No changes to Post-level critique (sections, `update_post_section`, section templates) — this is additive, a second independent place critique can live.
- No search-indexing of photo-level critique text (`search_vector` stays post-only, per the existing spec's search design — extending it is a separate, deliberately deferred decision).
- No bulk critique/rating UI — this page is single-photo only, same scope as the Lightbox it replaces.

## Data model

Add one nullable column to `Photo`:

```python
critique_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
```

New additive Alembic migration (same pattern as the existing `add_photo_rating` migration). No new tables, no changes to `search_vector`.

## Service + REST

Extend `PhotoUpdate` (`core/schemas.py`) with `critique_markdown: str | None = None`, and `core/services/photos.py::update_photo` to persist it — this is the same function/endpoint that already handles `rating`. No new REST route: `PATCH /photos/{photo_ref}` now accepts `{rating?, critique_markdown?}` together.

`PhotoRead` gains `critique_markdown` so it round-trips through `GET /photos`, `GET /photos/{ref}`, and MCP's `get_photo`/`list_photos`.

## MCP

New tool, `critique_photo(photo_id_or_short_code: str, critique_markdown: str) -> dict`, calling `photos.update_photo` with `PhotoUpdate(critique_markdown=...)`. Kept separate from `rate_photo` (matches the existing one-tool-per-concern pattern: rating, tags, and critique are each their own tool). `get_photo`/`list_photos` already return the full `PhotoRead`, so the agent can read an existing critique before overwriting it — no extra tool needed for that.

### AGENTS.md update

Add a note to `### Where feedback goes` clarifying that when the user hasn't asked for a post (just "critique this photo" / a single photo with no publication intent), critique goes via `critique_photo` + `rate_photo` + `add_tags` directly on the photo, using the same critique-writing rules (`### How to write the critique`) as AI Notes. The Post-based flow remains the default when the user is building a publication.

## Frontend

### Routing

New route `/photos/:photoRef` (`photoRef` = id or short_code, resolved the same way the backend already resolves photo refs). Replaces the Lightbox modal entirely — `Lightbox.tsx` is deleted, and every place that currently opens it (Library grid, Post editor's photo strip) instead navigates to this route.

Navigating from a list (Library grid, a Post's photo strip) passes the ordered list of photo ids/short_codes via React Router `location.state`, so prev/next work against "the list you came from." Landing on the URL directly (e.g. a shared link, or a page refresh) with no `location.state` falls back to single-photo mode — no prev/next chevrons shown.

### Layout

- **Header bar**: back button (browser back, or Library if no history), short_code badge, delete (with the existing confirm-inline pattern), copy-original-path, download-original link.
- **Photo area**: `medium` derivative, same choice as the Lightbox and for the same reason — a browser can't render HEIC (the default iPhone format) in an `<img>` tag except in Safari, so the raw original silently blanks out for any HEIC photo (see the `Lightbox.tsx` gotcha in `CLAUDE.md`); `medium` is always a JPEG re-encode at ~1600px, high enough resolution for a detail view. `object-contain`, aspect ratio reserved from `width`/`height`. Takes up the remaining width next to the critique panel; when the panel is collapsed, the photo area's container grows to fill the freed space — same `object-contain` behavior, so the image never upscales past its natural size or changes aspect ratio, it just gets more room to lay out in. "Download original" in the header still gives access to the exact uploaded bytes.
- **Critique panel** (collapsible, right side): a collapse/expand toggle; Markdown critique editor (edit-in-place, following `SectionEditor.tsx`'s existing pattern: click to edit, autosave/save-on-blur, rendered via `MarkdownRenderer` when not editing); tags (chips with a small × to remove, plus a text input + Enter to add, wired to the existing `add_tags`/`remove_tags` REST endpoints); linked posts, shown as links (read-only — attaching to a post is a separate flow, not part of this page).
- **Bottom bar**: rating control — numeric input, range 0–10, step 0.5, displayed as "7.5/10" — replacing the Lightbox's star picker. Same `useUpdatePhoto` mutation, now also carrying `critique_markdown` when the panel saves.
- **Prev/next**: chevron buttons + arrow-key navigation across the passed-in list, updating the route (`navigate`, preserving `location.state`).

### Components touched

- New: `frontend/src/pages/PhotoDetail.tsx` (or similar) — the page itself.
- Deleted: `frontend/src/components/Lightbox.tsx`.
- Updated: `Library.tsx` (`PhotosView`'s `onClick` navigates instead of `setOpenIndex`), `PostEditor.tsx` (wherever it currently opens the Lightbox for a post's photos), `App.tsx`/router config (new route).
- Reused as-is: `SectionEditor.tsx`'s edit-in-place pattern (referenced, not imported, since it's Post-section-specific — the critique panel gets its own small editor component following the same interaction pattern), `MarkdownRenderer.tsx`, `TagChip.tsx`, `mediaUrl` helper.

## Testing

- Backend: integration test for `PATCH /photos/{ref}` round-tripping `critique_markdown`; MCP tool contract test for `critique_photo` (added to `test_list_tools_matches_spec`'s expected set, plus a dedicated test writing then reading a critique via `get_photo`).
- Frontend: Vitest/RTL test(s) for the new page — renders photo + critique + rating, collapses panel, edits critique, adds/removes a tag; update/remove any existing `Lightbox.test.tsx` in favor of the new page's tests. Playwright E2E: seed a photo via API, navigate to `/photos/:id`, verify critique/rating/tag round-trip through a reload.
