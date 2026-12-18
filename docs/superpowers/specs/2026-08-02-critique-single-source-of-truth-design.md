# Critique single source of truth: migrate post critique to photos — design spec

Date: 2026-08-02

## Problem

The previous change added `Photo.critique_markdown` so a photo can be critiqued standalone, without a Post. But existing critique text for photos that *are* in posts still only lives embedded in each post's `ai_notes` section, as one large Markdown blob with a `### CODE — description` heading per photo (the convention documented in `AGENTS.md`'s "How to write the critique"). Two problems follow from that:

1. **Existing critique never migrated.** Every photo already critiqued through a post has `Photo.critique_markdown = null` — the photo detail page shows nothing for it, even though a full write-up exists, buried in its post's `ai_notes` text.
2. **Going forward, writing a critique in a post and writing it to the photo would be two separate, driftable copies** — unless something keeps them in sync, or (the direction confirmed here) the photo becomes the *only* place per-photo critique is stored, full stop.

## Real data checked before designing this

Queried the live prod DB (27 posts) to ground the design instead of assuming:

- Every post has exactly one `ai_notes` section (template key `ai_notes`), and every photo write-up inside it follows `### CODE — description` exactly, confirmed against real content (e.g. `### C0KY — food stall window with festoon bulbs`).
- At least one real post (`a6be4fc2…`, "Chinatown, Bangkok") has a genuine closing **`## Looking across these photos`** synthesis paragraph — substantial, valuable prose referencing multiple photos together (e.g. calling out a 3-photo "teaching sequence" KWXW→WQ9Y→PG1A) that cannot live on any single photo.
- One large post (`db9e1dbc…`, "Talat Noi, BKK", ~79 photos) has `## Batch 1` / `## Batch 2` / `## Batch 3` dividers — a pure writing-process artifact from the batched-critique workflow (`AGENTS.md`'s "Large posts" section), not real content.

These findings directly shaped the design below: post-level prose is real and needs somewhere to live; batch markers don't and should be dropped.

## Direction (confirmed)

**`Photo.critique_markdown` (+ new `Photo.critique_title`) becomes the only place a photo's write-up is stored.** No copy remains in any post's section content. The post's `ai_notes` section shrinks to just the two genuinely post-level pieces: the opening intro paragraph and the closing "looking across these photos" synthesis.

## Data model

Add one column, alongside the existing `critique_markdown`:

```python
# Short caption from the photo's critique heading (e.g. "cat statue, tight
# portrait crop") — was folded into the post's "### CODE — description"
# heading before critique moved to live on the photo directly. Settable via
# critique_photo or manually on the photo detail page.
critique_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
```

`PhotoRead`/`PhotoUpdate` gain `critique_title: str | None = None` (same defaulted pattern as `critique_markdown`, for the same "stay optional in generated TS types" reason). MCP's `critique_photo` tool gains an optional `critique_title: str | None = None` parameter.

## Post section storage

No schema change to `PostSection` — `ai_notes`'s `content_markdown` keeps its single `Text` column, but its *content* changes shape: it now holds only the intro + wrap-up, split by a documented convention rather than a new field:

- Everything **before** the first line matching `^## ` is the intro.
- From that `## ` line **onward** is the wrap-up (heading included).
- If no `## ` line exists, the whole stored value is intro; there's no wrap-up.

This matches the real data exactly (`## Looking across these photos` is the only `##`-level heading used today, once batch dividers are gone) and needs no migration of the section's own schema — only its *content* shrinks.

## Reading a post's critique — no backend assembly needed

Checked `core/services/posts.py::get_post` and `mcp_server/tools.py::get_post`: both already return `PostDetailRead.photos: list[PhotoRead]`, in post-photo order, as full objects — meaning once `critique_markdown`/`critique_title` are on `Photo`, **every existing `get_post` caller (REST, MCP, the Post editor) already has everything it needs** to present intro → each photo's write-up → wrap-up, without the backend gluing a merged Markdown string together anywhere. This is a simplification over the earlier "auto-sync" idea, not an extra piece to build:

- **Frontend (`PostEditor.tsx`)**: the AI Notes reading view changes from "one editable blob containing everything" to: the (now short) `ai_notes` section content rendered as today up to its `## ` split point (intro), then a loop over `post.photos` rendering each one's `critique_title`/`critique_markdown` (read-only here — editing a photo's write-up happens on the photo detail page, consistent with `critique_markdown` already being edited there, not in the Post editor), then the wrap-up half of the section content. This reuses `MarkdownRenderer`'s existing per-photo pinned-image layout — it already expects to render one block per photo; the block's *source* changes from "a slice of the shared blob" to "this photo's own fields."
- **MCP**: `get_post`'s docstring gets a note explaining where per-photo critique now lives (`photos[].critique_markdown`/`critique_title`), so an agent reading a post to critique newly-added photos knows to check `photos[]`, not expect it inline in `sections[].content_markdown` anymore.

## Guardrail: `update_post_section` rejects per-photo headings

To stop the duplication problem from silently reappearing (an agent, out of habit or a stale client's cached instructions, appending a `### CODE` block into `ai_notes` again): `core/services/posts.py::update_post_section` validates incoming `content_markdown` for **any** line matching `^### ([A-Z0-9]{4})\b` where the code matches one of the post's attached photos, and rejects with a clear error (`"Photo write-ups now live on the photo — call critique_photo(<code>, ...) instead of writing '### <code>' into a post section."`). This applies to `update_post_section` generically (not special-cased to the `ai_notes` key) since the actual invariant — a photo's critique text belongs on the photo, never in a post section — doesn't depend on which section someone tries to stuff it into.

## Migration: standalone script, not an Alembic data migration

`backend/scripts/migrate_critique_to_photos.py`. Deliberately **not** folded into the Alembic chain — this is content-parsing logic with real edge cases (multi-code headings, stray batch dividers, a heading code that doesn't match any attached photo), applied once to real critique writing the user cares about; it deserves a dry-run report a human looks at before it touches production content, not a migration that runs unattended on every fresh deploy.

For each post with a non-empty `ai_notes` section:

1. Discard any `## Batch N` divider lines entirely (pure workflow artifact, confirmed against real data, no reader value).
2. Split the remaining content on `^### ` lines. Text before the first is the intro; if the content also has a genuine `## Looking across…`-style trailing heading (i.e. a `## ` line that appears **after** the last `### ` line, not between two `### ` lines), that becomes the wrap-up — everything else is a per-photo block.
3. For each `### ` block: extract the heading's short_code(s) via the same regex the frontend already uses (`MarkdownRenderer.tsx`'s `SHORT_CODE_SPLIT_RE`); if multiple codes appear in one heading (a near-duplicate cluster), only the **first** gets the critique (matches the existing documented convention that the first code is the section's "keeper" photo). Extract the caption from the heading text after the code (the `— description` part) as `critique_title`; the rest of the block, trimmed, is `critique_markdown`.
4. Skip writing to a photo that isn't actually attached to this post, or that already has `critique_markdown` set (idempotent — safe to re-run after some photos have already been critiqued the new way) — both cases get logged to the dry-run report instead of silently applied.
5. Rewrite the post's `ai_notes` section content to just `intro` + (`wrap-up` if present) — i.e., strip every `### ` block out.

Run as `uv run python scripts/migrate_critique_to_photos.py` (dry-run, prints a report: N posts scanned, N photos would be updated, list of any skipped/ambiguous cases) then `uv run python scripts/migrate_critique_to_photos.py --apply` to actually write.

## AGENTS.md / Claude Project instructions updates

- `### How to write the critique`: replace "write into `update_post_section`" with "call `critique_photo` per photo (with `critique_title`), still `rate_photo` and `add_tags` alongside it as today." The intro/wrap-up framing (opening framing sentence, closing "looking across these photos" section) is now the *only* thing that goes into `update_post_section` on `ai_notes`.
- `### Large posts (100s of photos)`: drop the "append each batch to AI Notes" step and the `## Batch N` marker convention entirely — since critique no longer accumulates in one shared doc, there's nothing to batch-append; the agent just works through photos in batches calling `critique_photo`/`rate_photo`/`add_tags`, and only touches `update_post_section` once, at the very end, to write the intro/wrap-up.
- `### Where feedback goes`: update to state photo write-ups live on the photo (`critique_photo`), and `ai_notes` is now specifically the post-level frame (intro + cross-photo synthesis), not a place individual photo write-ups go.
- Same edits mirrored into the Claude Project custom instructions (outside this repo — the user pastes them in manually, same as last time).

## Non-goals

- No UI surfacing of `critique_title` in the Library grid or search results yet — it's stored and shown on the photo detail page and in the assembled post reading view, nothing more for this change.
- No change to `my_notes` or `tips_to_improve` sections — this is scoped to `ai_notes` critique content specifically.
- No retroactive re-writing of critique prose quality — migration moves text as-is, it doesn't improve or re-generate it.

## Testing

- Backend: migration script gets its own test module using fixture Markdown blobs (single photo, multi-code heading, batch-divider post, wrap-up-present and absent, already-critiqued-photo skip case) — run directly against the parsing function, not requiring a live DB round-trip for every case, plus one end-to-end test against a real `db_session` fixture confirming a full post gets correctly split and its photos correctly updated.
- `update_post_section`'s new guardrail: integration test confirming a `### <attached-photo-code>` heading is rejected with a clear error, and that unrelated `### ` text (not matching any attached photo's code) is still allowed through.
- MCP: `critique_photo` test extended to cover `critique_title`; `get_post` test confirming `photos[].critique_markdown`/`critique_title` round-trip.
- Frontend: `PostEditor` test confirming the AI Notes view renders intro → per-photo blocks (from `post.photos[]`) → wrap-up, and that a photo's write-up is not editable from that view (no textarea/click-to-edit on the per-photo block).
