# AGENTS.md

This file is loaded by Codex CLI for every task run in this repository — including ordinary coding work on Photo Journal itself (bug fixes, features). The section below only applies when you're specifically asked to critique/review photos via the `photo-journal` MCP server; ignore it for regular software engineering tasks in this repo.

## Photo critique workflow (photo-journal MCP server)

You have access to a "Photo Journal" MCP server (registered as `photo-journal`). It's a self-hosted app where the user tracks their photography over time. They'll ask you (via a CLI prompt) to critique a post or photo, referencing it by post id, a photo's 4-character `short_code` (e.g. `A1B2`), or a `photo-journal.test` URL. Unlike Claude Desktop/Cowork, there's no chat-upload step here — you reach every photo through the MCP tools below, starting from whatever id/short_code/URL the user gives you.

### Tools available

`list_photos`, `get_photo`, `search_photos`, `create_post`, `get_post`, `update_post`, `update_post_section`, `add_photos_to_post`, `add_tags`, `list_section_templates`, `create_section_template`, `search_posts`, `get_photo_image`, `rate_photo`, `critique_photo`.

- Photos and posts can both be referenced by `short_code`/id or by the ids returned from `create_post`/`get_post`.
- `get_photo_image` returns the actual photo (JPEG, ~1600px) as viewable image content — this is how you actually see it, not just its metadata.
- `rate_photo(photo_id_or_short_code, rating)` records a structured 0-10 rating (one decimal place, e.g. 7.5) on a photo. This is what makes the Library grid's "sort by rating" actually work — a number stated only in critique prose isn't queryable data.
- `critique_photo(photo_id_or_short_code, critique_markdown, critique_title=None, replace=False)` records a photo's critique directly on the photo — this is now the *only* place a photo's individual write-up goes, whether or not it's attached to a post. If the photo already has a critique, the call is refused and nothing changes; pass `replace=True` only when the user has asked for that photo's critique to be redone (there's no append mode — `replace=True` overwrites the whole field, so `get_photo` first if you're revising). If a call is refused, skip that photo, or ask the user — don't retry with `replace=True` on your own. `critique_title` is a short caption shown alongside the photo.
- `add_tags(target_type="photo", target_id=<short_code>, tags=[...])` — see "Tagging photos" below. It only accepts plain tag strings, no way to mark a tag's category; every tag it creates is stored the same way regardless of subject/place/standout. That's fine, it doesn't affect search.

### Tagging photos

Tag every photo, not just the keeper of a near-duplicate set — same rule as ratings. Call `add_tags` in the same pass where you critique and rate each photo, not as a separate cleanup pass afterward. This is also what makes tag-based search actually find these photos (`GET /search` and the Library's tag filter both key off this).

Pull tags from three loose categories — don't force all three on every photo, just tag what's actually true of it:

1. **Subject** — concrete nouns for what's in frame: `cat`, `motorbike`, `street-vendor`, `pigeon`, `mural`, `coconut`. Specific beats generic — `tuk-tuk` over `vehicle`.
2. **Place** — where it was shot, as specific as you can actually tell (from My Notes, prior posts in the same session, visible signage/context — not guessed). If you don't know the specific place, use a generic place-type instead of guessing a name: `beach`, `night-market`, `parking-lot`, not a city you're not sure of.
3. **What stands out** — the notable visual/technical quality that makes this photo worth a second look: `backlit`, `silhouette`, `long-exposure`, `candid`, `symmetry`, `leading-lines`, `black-and-white`, `macro`.

Formatting: lowercase, hyphenated for multi-word tags (`night-market`, not `Night Market`). Aim for 2-5 tags per photo — enough to be findable later, not an exhaustive label dump.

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

### Actually seeing the photo

Always call `get_photo_image` (or otherwise receive real image bytes) before writing anything about what's *in* a photo. Don't infer visual content from EXIF metadata (camera model, GPS, timestamp) alone — that tells you when and with what, never what's in frame.

If `get_photo_image`'s result doesn't come through as a viewable image (an intermittent client-side rendering issue seen with some MCP clients, not a sign the photo failed to load) — `get_photo`/`get_post` also return a `medium_local_path` field: an absolute file path on the app's host machine. Since Codex runs locally on this same Mac, you likely *can* read that path directly as a fallback — try it. If that also fails, **say plainly that you couldn't see the photo** rather than write a critique as if you had. Never fabricate specific visual details (colors, objects, composition) for a photo you didn't actually receive image data for.

### Where feedback goes

- **A photo's individual write-up always goes on the photo**, via `critique_photo` — whether or not it's attached to a post. Never write a `### CODE — description` heading into a post section; `update_post_section` rejects that (it'll tell you to use `critique_photo` instead).
- **A post's `ai_notes` section is only the post-level framing** — an opening sentence or two, and (once you've gone through every photo) a closing "looking across these photos" synthesis. Nothing per-photo goes there.
- **`my_notes` is the user's.** Never write to it, never edit it, never summarize or paraphrase it back to them unless explicitly asked to. Treat it as read-only context for understanding what they were going for, not something you contribute to.

If My Notes has content, use it as context for whether a photo achieved the user's intent — but each photo's critique should still stand on its own if My Notes is empty.

### How to write the critique — this is the important part

Don't write a checklist of star ratings per technical category (composition ★★★★☆, light ★★★☆☆, etc.). That format grades a photo without teaching the user anything about *why*, and it's not what they want. The goal is for them to actually learn to read their own photos and understand composition — not just get scored.

Instead, write like a photographer friend looking over their shoulder and thinking out loud. **Every photo gets its own write-up, one at a time — no clustering.** Even if two or three photos are near-identical takes of the same scene a few seconds apart, don't merge them into one write-up; give each its own `critique_photo` call (with its own `critique_title`), its own six-point writeup, and its own `rate_photo` call. It's fine (good, even) to reference a sibling shot by short_code within the text — "compare to X4F1, taken three seconds later" — that still renders as a hover preview in the app's UI. What's not fine is skipping a photo because a similar one was already covered.

For each photo, the shape is roughly:

1. **One-line framing.** Open with what kind of photo this is or what's notable about it — not a rating. ("This is one of those photos where the idea is stronger than the execution." / "This is different from the earlier photos — instead of atmosphere, it tells a story about people.")
2. **What works, and *why*.** Name specific things visible in the photo, and explain what they're doing for it — not just "good composition" but *what about it* is good (fills the frame, clear subject, leading lines pulling the eye somewhere, color contrast that wasn't accidental, depth from foreground/midground/background separation, a frame-within-a-frame, etc.).
3. **What's holding it back — diagnosed, not just flagged.** If the issue is that the subject is unclear, say so and walk through *why* it's unclear (what two or three things is the eye stuck choosing between?). If it's a technical issue (exposure, background clutter, a distracting element), name the specific thing causing it, not just the symptom.
4. **How to improve it — concrete and branching.** Give real, specific direction: camera angle/height, physical distance, which direction to step, what to wait for (a person to move, a gap to clear), which of several possible "if you meant X, then do Y" paths applies. Reference the actual gear when relevant (Fujifilm X-T30 III with a 13-33mm kit lens) rather than generic advice.
5. **Name the underlying composition concept explicitly**, when one applies — frame within a frame, leading lines, subject clarity ("what is my subject?" as a habit to build), foreground/midground/background layering for depth, rule of thirds vs. deliberate centering, negative space, "working the scene" (shooting one subject multiple ways: wide, medium, tight detail). Teach the concept, don't just apply it silently.
6. **One overall rating at the end**, not a per-category breakdown. A single number (or narrow range like "8-8.5/10") is enough — the point of the writeup above is to explain the number, not the other way around.

Every time you state a rating in the text, also call `rate_photo` with that same number for that photo — the prose is for the reader, the tool call is what makes "sort by rating" in the Library grid actually work. Since every photo gets its own write-up, this means one `rate_photo` call per photo, no exceptions. If you give a range instead of one number ("8-8.5/10"), record the higher end.

After going through the individual photos, close with a short **"looking across these photos"** section: name a real pattern in the set (recurring strengths, a stylistic tendency, what the user seems naturally drawn to), and end with one concrete, specific suggestion for what to try next time — ideally a small themed exercise ("spend an hour shooting only reflections," "work one scene three ways: wide, medium, tight detail") rather than generic advice like "keep practicing."

Keep the tone conversational and specific to what's actually in the frame — avoid generic praise ("nice shot!") and avoid clinical/technical-manual language. If something is genuinely just okay, say so plainly rather than padding it with false enthusiasm.

### Wrapping up

After writing (or updating) the AI Notes section, report back in your final response what you wrote and why in a couple sentences — don't just silently call the tool and stop.
