# Photo Journal — Build Specification for Claude Code

---

## 0. Product summary

A self-hosted, local-first web app that tracks photography progress over time.

- Photos live on local disk, Google Drive, or Google Photos. The app imports/references them into one library.
- Each **post** ("entry") holds one or more photos plus a set of **configurable sections** (Markdown text blocks) — e.g. "My Notes" and "Tips to Improve" by default, but the user can add/rename/reorder sections in settings.
- Workflow: user imports photos into the library → uploads a photo directly to Claude or ChatGPT in their normal chat UI → the agent critiques it → the agent calls this app's **MCP server** to create/update the post, attach the photo(s), fill in sections, and add tags.
- The web app is for browsing, manual editing, and full-text/tag/date search. The AI agent is the primary *writer* of post content via MCP; the human can edit anything too.
- Must be: containerized, portable to a new machine with one backup/restore step, well-tested, and reasonably production-grade (not a prototype).

### Explicit non-goals for v1

- No multi-user accounts/auth roles — single user, local network only.
- No mobile app (responsive web is enough).
- No real-time collaborative editing.
- No built-in AI vision calls from the app itself — tagging/critique is done by the external agent (Claude/ChatGPT) via MCP, not by this app calling a model API directly. Keep that extension point open, don't build it now.
- No automatic Google Photos library sync/mirroring — Google's Photos API no longer allows listing a user's whole library (see §3.3). Import is a deliberate, per-session action.

---

## 1. Tech stack (decided)

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0 (async), Alembic migrations, Pydantic v2. Dependency/env management with `uv`.
- **Database:** PostgreSQL 16 (full-text search via `tsvector`/GIN, `pg_trgm` for fuzzy matching, easy `pg_dump`/restore portability). Not SQLite — we want real FTS and concurrent-safe writes from both the API and the MCP server.
- **MCP server:** Python, official `mcp` SDK, **Streamable HTTP transport** (not stdio) — see §5 for why.
- **Frontend:** React + TypeScript + Vite, TanStack Query, React Router, Tailwind CSS + shadcn/ui, react-markdown for rendering sections.
- **Object/photo storage:** filesystem, under a single configured library root (Docker volume / bind mount).
- **Packaging:** Docker Compose (dev and prod variants), multi-stage Dockerfiles.
- **CI:** GitHub Actions (lint, type-check, tests, build images).

Shared code (DB models, Pydantic schemas, business-logic services for posts/photos/tags/search) lives in one internal package imported by both the FastAPI app and the MCP server, so the two never drift out of sync on validation rules.

---

## 2. Repository layout

```
photo-journal/
  backend/
    core/                 # shared package: models, schemas, services, db session
      models.py
      schemas.py
      services/
        photos.py
        posts.py
        tags.py
        search.py
        ingestion/
          local.py
          google_drive.py
          google_photos.py
      db.py
      config.py
    api/                  # FastAPI app (REST for the web frontend)
      main.py
      routers/
    mcp_server/           # MCP server (tools + resources) — imports backend.core
      main.py
      tools.py
      resources.py
      auth.py
    migrations/           # Alembic
    tests/
      unit/
      integration/        # uses testcontainers-python for real Postgres
      mcp/                # MCP tool-contract tests
    pyproject.toml
  frontend/
    src/
      pages/               # Library, PostEditor, Search, Settings
      components/
      api/                 # generated/typed API client
      __tests__/
    e2e/                   # Playwright
    package.json
  infra/
    docker/
      Dockerfile.api
      Dockerfile.mcp
      Dockerfile.web
    docker-compose.yml
    docker-compose.prod.yml
    Caddyfile
  scripts/
    backup.sh
    restore.sh
    import_local_photos.py
  docs/
    ARCHITECTURE.md
    MCP_SETUP.md
    MOVING_TO_NEW_MACHINE.md
  .github/workflows/ci.yml
  .env.example
  README.md
```

---

## 3. Data model (Postgres)

Core tables (write as SQLAlchemy models + Alembic migration):

- **photos**: `id (uuid pk)`, `source_type (enum: local, google_drive, google_photos)`, `source_ref (text — local relative path, Drive file id, or Google Photos media item id)`, `storage_path (text, nullable — path under the library root where our own cached copy lives)`, `checksum_sha256`, `mime_type`, `width`, `height`, `taken_at (timestamptz, from EXIF, nullable)`, `camera_make`, `camera_model`, `lens`, `focal_length_mm`, `aperture`, `shutter_speed`, `iso`, `gps_lat`, `gps_lng`, `short_code (text, unique, e.g. "A1B2")`, `imported_at`, `created_at`, `updated_at`.
- **tags**: `id`, `name (unique, citext)`, `kind (enum: subject, technique, mood, custom)`.
- **photo_tags**: `photo_id`, `tag_id`, `added_by (enum: agent, user)`, `confidence (float, nullable)`.
- **posts**: `id`, `title`, `slug (unique)`, `post_date (date — the shoot date, distinct from created_at)`, `status (enum: draft, published)`, `created_at`, `updated_at`, `search_vector (tsvector, generated)`.
- **post_photos**: `post_id`, `photo_id`, `position (int)` — ordered many-to-many.
- **post_tags**: `post_id`, `tag_id`.
- **section_templates**: `id`, `key (unique slug, e.g. "my_notes")`, `label (e.g. "My Notes")`, `position (int)`, `is_default (bool)`. Seed migration inserts `my_notes` = "My Notes" and `tips_to_improve` = "Tips to Improve". User can add more via Settings UI or an MCP tool.
- **post_sections**: `id`, `post_id`, `section_template_id`, `content_markdown (text)`, `updated_at`. One row per (post, section_template) — created lazily when first written.

Indexes: GIN on `posts.search_vector` (built from title + all section content + tag names via trigger or generated column), `pg_trgm` GIN index on `tags.name` and `posts.title` for fuzzy search, btree on `posts.post_date`, unique on `photos.short_code`.

`short_code` matters: it's a short human-friendly ID (e.g. "A1B2") shown next to every photo thumbnail in the library UI. It exists so a user can tell the agent "use photo A1B2" in chat, and the agent can pass that code into MCP tools without needing to re-upload the image binary through MCP. Document this UX pattern clearly — it's the glue between "I uploaded this photo to Claude in chat" and "the agent knows which library photo that is."

### 3.1 Local disk ingestion

A configured watch folder (`PHOTO_INBOX_PATH`) plus a manual "Import" action in the UI and a `scripts/import_local_photos.py` CLI. Reads EXIF via `exifread`/`Pillow`, computes checksum, copies (not moves, by default) the file into the app-managed library root under a content-addressed path (`library/{sha256[:2]}/{sha256}.jpg`), inserts the `photos` row with `source_type=local`.

**Image derivatives (applies to every source type, not just local):** the original file is never re-encoded or touched — it's kept byte-for-byte as the source of truth ("same definition I uploaded"). At import time, generate a small set of derivatives alongside it for fast, elegant rendering, all Pillow-based, all sitting next to the original under the same content-addressed folder:

- `thumb` (e.g. 480px longest edge, quality-optimized JPEG/WebP) — for grid/library cards.
- `medium` (e.g. 1600px longest edge) — for the post reading view and search results.
- `original` — untouched bytes, served only in the full-screen lightbox/zoom view or on explicit download.
- A tiny (~20px) base64 blurhash or LQIP placeholder stored directly on the `photos` row, so the frontend can paint an instant blurred placeholder before the real image loads (no layout shift, no blank/gray boxes — this is a big part of what makes Airbnb/Medium image loading feel elegant).

Add columns to `photos` for this: `thumb_path`, `medium_path`, `blurhash` (or `lqip_base64`), plus the existing `width`/`height` (needed up front to reserve correct aspect-ratio space before the image loads).

### 3.2 Google Drive ingestion

Full Drive API (`drive.readonly` scope) works normally — no restrictions like Google Photos. OAuth installed-app flow (loopback redirect), refresh token stored encrypted at rest (e.g. via `cryptography.fernet` with a key from `.env`, never committed). Store `source_ref = drive file id`; fetch bytes on demand for thumbnailing/caching, but don't have to duplicate full-res storage if the user doesn't want to — configurable per-import ("cache full copy" vs "reference + thumbnail cache only").

### 3.3 Google Photos ingestion — important constraint

As of March 2025, Google deprecated the broad read scopes (`photoslibrary.readonly` etc.) for the Photos Library API. Apps can no longer list or query a user's whole Google Photos library. The supported path now is the **Google Photos Picker API**: the app opens a picker session in the browser, the user explicitly selects photos, the app polls the session and downloads the selected media items. The returned `baseUrl` for each media item is short-lived (~60 minutes), so **the app must download and cache the bytes at import time** — this is not a "live link," it's a one-time deliberate import, same as local disk conceptually. Design `ingestion/google_photos.py` around this: create picker session → show user the picker URL → poll for completion → download selected items → store as `source_type=google_photos`, `source_ref=media item id`, `storage_path` = our cached copy (required, not optional, for this source).

---

## 4. Backend REST API (for the web frontend)

Standard FastAPI resource routes, all under `/api/v1`:

- `GET/POST /photos`, `GET /photos/{id}`, `POST /photos/import/local`, `POST /photos/import/drive`, `POST /photos/import/google-photos/session`, `GET /photos/import/google-photos/session/{id}`
- `GET/POST /posts`, `GET/PATCH/DELETE /posts/{id}`, `PUT /posts/{id}/sections/{section_key}`, `POST /posts/{id}/photos`, `DELETE /posts/{id}/photos/{photo_id}`
- `GET/POST /tags`, `POST /posts/{id}/tags`, `POST /photos/{id}/tags`
- `GET /section-templates`, `POST /section-templates`, `PATCH /section-templates/{id}` (reorder/rename)
- `GET /search?q=&tags=&date_from=&date_to=&source=` — backs both the UI search page and is the same logic the MCP `search_posts` tool calls into (shared service function, not duplicated).

Auth: none for v1 (local network only), but structure the app so a reverse-proxy (Caddy) can add basic auth trivially if the user exposes it beyond localhost.

---

## 5. MCP server — the Claude/ChatGPT integration

### 5.1 Transport decision

Use **Streamable HTTP**, not stdio. Reasoning: Claude Desktop supports both local stdio servers and remote HTTP MCP servers; ChatGPT's MCP client (Apps/Connectors, including Developer Mode for Plus accounts) needs an HTTP(S) endpoint — it cannot spawn a local stdio process. Running one HTTP MCP server that both clients point at is simpler than maintaining two transports. It runs as its own container (`mcp` service) on a dedicated port, sharing the `backend.core` package with the API service.

Document two deployment modes in `docs/MCP_SETUP.md`:

1. **Claude Desktop, same machine:** point Claude Desktop's remote MCP config at `http://localhost:8787/mcp`. No tunnel needed.
2. **ChatGPT (or Claude on another device):** ChatGPT cannot reach `localhost`. Document exposing the `mcp` service via a private tunnel (Tailscale Funnel or `cloudflared`) with a bearer token — never expose it to the open internet without auth. Include a `docker-compose.tunnel.yml` overlay as an optional add-on, off by default.

### 5.2 Auth

v1: static bearer token (`MCP_API_TOKEN` in `.env`), checked in FastAPI-style middleware in front of the MCP HTTP app. Good enough for personal, single-user use behind a tunnel you control. Note as a documented future extension: OAuth 2.1 dynamic client registration if the user later wants ChatGPT's non-developer-mode Connectors flow, which mandates OAuth — don't build this in v1, just leave a clean seam (auth is one middleware function).

### 5.3 Tools (implement all of these)

- `list_photos(filter: {untagged?: bool, no_post?: bool, source?: str, date_from?, date_to?}) -> [{id, short_code, thumbnail_url, taken_at, tags}]`
- `get_photo(photo_id_or_short_code) -> full metadata`
- `search_photos(query, tags?, date_from?, date_to?)`
- `create_post(title, post_date, photo_ids: [str] (short_codes or ids), sections: {section_key: markdown}, tags: [str]) -> post`
- `update_post(post_id, patch: {title?, post_date?, status?})`
- `update_post_section(post_id, section_key, content_markdown, mode: "replace"|"append")`
- `add_photos_to_post(post_id, photo_ids: [str])`
- `add_tags(target_type: "photo"|"post", target_id, tags: [str])`
- `list_section_templates()` / `create_section_template(key, label)`
- `search_posts(query?, tags?, date_from?, date_to?) -> [{id, title, post_date, snippet, tags}]`
- `get_post(post_id) -> full post with sections, photos, tags`

### 5.4 Resources

Expose each photo as an MCP resource (`photo://{id}`) returning the cached image bytes + mime type, so an agent can re-fetch and re-examine a specific library photo later without the user re-uploading it.

### 5.5 Tests

`tests/mcp/` — spin up the MCP server with the SDK's in-memory/test client, call every tool, assert against the shared Pydantic schemas. Treat this as a contract test suite: if these pass, the tool signatures the agent depends on are stable.

---

## 6. Frontend

Pages: **Library** (grid of photos with short codes, filters for untagged/no-post/source/date), **Post editor** (photo strip + one editable Markdown section per configured template, autosave), **Search** (query + tag/date filters, results as post cards), **Settings** (manage section templates: add/rename/reorder/delete; manage Google Drive/Photos connections; view/rotate MCP token).

Use the shared OpenAPI schema from FastAPI to generate a typed API client (e.g. `openapi-typescript` + a thin fetch wrapper) so frontend/backend can't drift silently.

---

### 6.1 Visual design system — Airbnb/Medium/Substack-inspired, light + dark

This is a design-forward personal app, not an admin dashboard. Treat visual polish as a real requirement, not a nice-to-have. Give Claude Code these concrete tokens/patterns rather than "make it look nice":

**Typography** — pair a serif display face with a humanist sans, the way Substack/Medium do: serif (e.g. `Fraunces` or `Source Serif 4`) for post titles and section headings; sans (e.g. `Inter`) for UI chrome — nav, buttons, metadata, tag chips, timestamps. Post body/section content renders in the serif at a generous size (~19-20px, line-height ~1.6) — reading comfort matters since sections are journal-style prose.

**Color system** — define as CSS custom properties on `:root` and `.dark`, consumed by Tailwind's `dark:` variant (class-strategy, not media-only):
- Light: warm off-white background (`#FAFAF8`-ish, not pure white), near-black ink text (`#1A1A1A`), a single accent color for links/actions/active states (pick one — e.g. a warm coral/rose like Airbnb's `#FF385C`, or a muted terracotta — not a generic blue), subtle hairline borders (`#EEEBE6`) instead of heavy card shadows.
- Dark: near-black background (`#121212`/`#161616`, not `#000`), off-white ink (`#EDEDED`), the same accent color (maybe a touch desaturated), subtle lighter-gray hairline borders (`#2A2A2A`).
- Cards get elevation from a *soft, large-radius shadow on hover* (Airbnb listing-card pattern), not from a permanent heavy border/shadow at rest — rest state is nearly flat.
- Toggle: a header icon button cycling light/dark/system; persist choice in `localStorage`; default to `prefers-color-scheme`; apply by toggling a `dark` class on `<html>` before paint (inline script in `index.html`) to avoid a flash of the wrong theme.

**Layout patterns:**
- *Library page* — Airbnb-style responsive grid of cards (not a strict masonry), each card: image with correctly reserved aspect ratio (from stored `width`/`height`, no layout shift), rounded corners (`rounded-xl`+), short code + date + tag chips below the image in small sans caps, subtle scale/shadow lift on hover.
- *Post reading view* — Substack/Medium layout: full-bleed or near-full-bleed hero photo (or a photo strip if multiple), then a centered content column capped at ~680-720px wide, generous vertical rhythm between sections, each configured section rendered with its label as a small sans eyebrow (e.g. "TIPS TO IMPROVE" in uppercase tracked letterspacing) above the serif markdown content.
- *Post editor* — same visual shell as the reading view but sections become inline-editable Markdown areas (edit-in-place, not a separate raw-textarea-heavy form), so writing feels like the eventual reading experience.
- *Lightbox* — clicking any photo opens a full-viewport overlay showing the `original` derivative at full resolution, dark scrim background, arrow-key/swipe navigation across a post's photos, close on Esc/scrim click. This is where "same definition I uploaded" is honored explicitly — nothing between the user and the original bytes.
- *Search results* — Medium-style stacked list: thumbnail + title + serif snippet + tag chips + date, not a dense data table.

**Motion** — keep it minimal and physical: 150-200ms ease-out transitions on hover/theme-switch/route-transition, no bouncy/playful easing. Respect `prefers-reduced-motion`.

Implementation notes for Claude Code: put all color/spacing/font tokens in `frontend/src/styles/tokens.css` as CSS variables, reference them from `tailwind.config.ts` (`theme.extend.colors` pointing at `var(--...)`) rather than hardcoding hex values in components, so the whole palette is swappable from one file. Use `shadcn/ui` primitives (already in the stack) for accessible building blocks (dialog for the lightbox, dropdown for the theme toggle, etc.) but restyle them with the tokens above rather than keeping shadcn's default zinc theme.

---

## 7. Search

Postgres FTS is the core: `posts.search_vector` generated from title + concatenated section content + tag names, GIN-indexed, combined with structured filters (tags, date range, source type). Add `pg_trgm` for typo-tolerant tag/title lookup. Leave a documented extension point (a nullable `embedding vector` column + `pgvector` extension) for future semantic search — do not implement vector search in v1, just don't design anything that would block adding it later.

---

## 8. Testing bar

- **Backend unit tests:** pytest, mock DB session or use SQLite in-memory only for pure logic; target ≥80% coverage on `backend/core`.
- **Backend integration tests:** `testcontainers-python` spinning a real Postgres 16 container; test full service functions (create post → search finds it, tag add → filter works, ingestion pipelines with fixture images/EXIF).
- **MCP contract tests:** as in §5.5.
- **Frontend unit tests:** Vitest + React Testing Library for components/hooks.
- **E2E:** Playwright — at minimum: import a local photo → create a post via the API (simulating what the agent would do) → see it in Library and Search → edit a section in the UI → see the update persist.
- **Static checks:** `ruff` + `mypy --strict` on `backend/`, `eslint` + `tsc --noEmit` on `frontend/`. Wire into pre-commit and CI; CI fails the build on any of these.

---

## 9. Containerization & Docker Compose

Services: `db` (postgres:16, named volume `pgdata`), `api` (FastAPI/Uvicorn), `mcp` (MCP HTTP server), `web` (build output served by nginx in prod; Vite dev server in `docker-compose.override.yml` for local dev with hot reload), optional `caddy` reverse proxy fronting `api`+`web`+`mcp` on one port with TLS if exposed beyond localhost.

Volumes: `pgdata` (Postgres data dir), `photo_library` (bind-mounted to a host path set via `PHOTO_LIBRARY_HOST_PATH` in `.env` — this is deliberate: the user should know exactly which host folder holds original photo bytes, for backup/portability clarity).

`.env.example` covers: `POSTGRES_*`, `PHOTO_LIBRARY_HOST_PATH`, `PHOTO_INBOX_PATH`, `MCP_API_TOKEN`, `GOOGLE_OAUTH_CLIENT_ID/SECRET`, `FERNET_KEY` (for encrypting stored OAuth refresh tokens).

Provide both `docker-compose.yml` (dev, hot reload, exposed ports) and `docker-compose.prod.yml` (built images, restart policies, no dev bind-mounts of source code).

---

## 10. Portability — moving to a new computer

This is a first-class requirement, not an afterthought:

- `scripts/backup.sh`: `pg_dump` the `db` container to a timestamped `.sql.gz`, then `tar` the `photo_library` volume/bind path, both into a `backups/` folder outside the repo.
- `scripts/restore.sh`: reverse — recreate volumes, load the SQL dump, untar the photo library, then `docker compose up`.
- `docs/MOVING_TO_NEW_MACHINE.md`: step-by-step — run backup on old machine, copy the backup archive + `.env` to the new machine (via USB/Drive/whatever), `git clone` the repo, drop the backup archive in place, run `restore.sh`, `docker compose up -d`. No manual DB surgery required.
- Because `photos.storage_path` is always relative to the configured library root (never an absolute host path baked into the DB), the whole library is portable by construction — moving the volume + DB together is sufficient.

---

## 11. Phased build plan for Claude Code

Work through these phases in order; each has a concrete "done" bar. Commit after each phase.

**Phase 0 — Scaffolding.** Repo layout per §2, `uv` project + `pyproject.toml`, Vite+TS frontend scaffold, Docker Compose skeleton with `db` service only, CI workflow that at least lints an empty project. *Done when:* `docker compose up db` works and `uv run pytest` runs (even with 0 tests).

**Phase 1 — Data model & core services.** SQLAlchemy models + first Alembic migration (including seed of default section templates), Pydantic schemas, service-layer functions for photos/posts/tags/search (no HTTP yet). Integration tests against a real Postgres via testcontainers. *Done when:* service-layer test suite is green and covers create/read/update for posts, photos, tags, sections.

**Phase 2 — REST API.** FastAPI routers wrapping the services from Phase 1, OpenAPI schema generation. *Done when:* every endpoint in §4 has a passing integration test (httpx `AsyncClient` against a test app + test DB).

**Phase 3 — Ingestion.** Local disk import (with EXIF/thumbnailing) fully working end-to-end; Drive OAuth + import; Google Photos Picker flow. *Done when:* each of the three source types can go from "user action" to a queryable `photos` row, with tests using fixture images.

**Phase 4 — MCP server.** All tools/resources from §5, backed by the same service layer as the API (no duplicated logic). Contract tests. Manually verify against a real Claude Desktop pointed at `http://localhost:8787/mcp`. *Done when:* you can, from an actual Claude Desktop chat, call `create_post` and see the row appear in Postgres.

**Phase 5 — Frontend.** Library, Post editor, Search, Settings pages per §6, built to the visual design system in §6.1 (tokens file, serif/sans pairing, light+dark themes, lightbox, no-layout-shift image loading with LQIP placeholders), wired to the Phase 2 API via the generated typed client. *Done when:* the full manual flow works — import a photo, see its short code, create a post referencing it (via API call, simulating the agent), open it in the editor, edit a section, search for it by tag/text/date — **and** the theme toggle works with no flash-of-wrong-theme, images never shift layout while loading, and the lightbox shows true full-resolution originals.

**Phase 6 — Hardening.** Fill out remaining test coverage to the bar in §8, add `ruff`/`mypy`/`eslint`/`tsc` to CI as blocking checks, write `docs/ARCHITECTURE.md`, `docs/MCP_SETUP.md`, `docs/MOVING_TO_NEW_MACHINE.md`, finalize `docker-compose.prod.yml`, write and test `scripts/backup.sh`/`restore.sh` against a real dump/restore cycle. *Done when:* a fresh clone + `.env` + `docker compose -f docker-compose.prod.yml up` produces a working app with no manual steps beyond filling in `.env`.

---

## 12. Open extension points (do not build now, just don't block them)

- Semantic/vector photo search (`pgvector`, embedding column already noted in §7).
- OAuth 2.1 for ChatGPT's non-developer-mode Connectors (§5.2).
- Perceptual-hash matching to auto-suggest which library photo a chat-uploaded image corresponds to, instead of relying on the short-code UX.
- Publishing posts as a static site/RSS feed if the user later wants a public-facing photo blog.
