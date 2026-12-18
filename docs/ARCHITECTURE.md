# Architecture

Photo Journal is a self-hosted, local-first photo journal where an AI agent (Claude/ChatGPT, via MCP) is the primary writer of post content, and a web app is used for browsing, manual editing, and search. This document explains how the pieces fit together; see `instructions.md` for the full product spec and `/docs/MCP_SETUP.md` for MCP-specific setup.

## Shared core, two entry points

```
                     ┌─────────────────┐
                     │  backend/core/  │
                     │  models.py      │
                     │  schemas.py     │
                     │  services/*.py  │
                     └────────┬────────┘
                    imported by both:
              ┌────────────────┴────────────────┐
              │                                 │
   ┌──────────▼──────────┐          ┌───────────▼───────────┐
   │  backend/api/        │          │  backend/mcp_server/   │
   │  FastAPI REST app     │          │  MCP Streamable HTTP   │
   │  (frontend talks here) │          │  (Claude/ChatGPT talk  │
   │                        │          │   here)                │
   └────────────────────────┘          └────────────────────────┘
```

`backend/core/` holds everything that isn't transport-specific: SQLAlchemy models, Pydantic schemas, and the service-layer functions that implement every piece of business logic (create a post, import a photo, search, etc.). Both `backend/api/` (the REST API the React frontend talks to) and `backend/mcp_server/` (the MCP tool server Claude/ChatGPT talk to) are thin translation layers on top of `core/services/`. Neither layer contains business logic of its own — an API router's job is "validate the HTTP request shape, call a service function, serialize the result," and an MCP tool's job is identical modulo the transport.

This is what guarantees `GET /api/v1/search` (REST) and the `search_posts` MCP tool can never silently diverge: they call the exact same `core/services/search.py::search_posts` function. If you find yourself writing logic inside a router or a tool function that isn't "parse input → call service → shape output," it belongs in `core/services/` instead.

### The service-layer contract

Documented in full at the top of `backend/core/services/__init__.py`. The short version:

- Every service function takes an `AsyncSession` as its first argument — never a FastAPI `Request`, never an MCP `Context`.
- Every service function accepts and returns only `core/schemas.py` Pydantic models — never raw ORM objects, never dicts.
- The service function commits its own transaction. Callers (routers, MCP tools) just open a session and close it.

This is what lets `backend/api/routers/*.py` and `backend/mcp_server/tools.py` call the identical functions without adapters.

## Request flow, two ways

**REST**: browser → `api/main.py` (CORS, exception handlers) → `api/routers/*.py` (validates via Pydantic, calls a service function via `Depends(get_session)`) → `core/services/*.py` → Postgres.

**MCP**: Claude/ChatGPT → `mcp_server/auth.py` (bearer token check) → `mcp_server/main.py` (FastMCP's Streamable HTTP app) → `mcp_server/tools.py` (opens its own session via `mcp_server/db.py::session_scope()`, since MCP has no per-request DI like FastAPI's `Depends`) → the same `core/services/*.py` → Postgres.

## Data model

Eight tables (`core/models.py`), matching §3 of the spec: `photos`, `tags`, `photo_tags`, `posts`, `post_photos`, `post_tags`, `section_templates`, `post_sections` — plus one additive table, `oauth_tokens`, needed for Google Drive's encrypted refresh-token storage (not in the original spec, called out in the migration).

**`posts.search_vector`** spans three tables (`posts`, `post_sections`, `post_tags`→`tags`), so it can't be a same-row `GENERATED ALWAYS AS` column. It's maintained by a Postgres trigger (`refresh_post_search_vector`, defined in the initial migration) that fires on writes to all three tables — this keeps full-text search correct regardless of what writes those tables, not just the app's service layer.

**`photos.short_code`** (e.g. `A1B2`) is the bridge between "I uploaded a photo to Claude in chat" and "the agent knows which library photo that is": a user says "use photo A1B2" and the agent passes that string into an MCP tool instead of re-uploading image bytes. `core/services/photos.py::resolve_photo` accepts either a UUID or a short_code everywhere a photo reference is needed.

## Ingestion: one pipeline, three sources

`core/services/images.py` (EXIF extraction, thumb/medium/LQIP generation) and `core/services/storage.py` (content-addressed paths: `library/{sha256[:2]}/{sha256}{ext}`) are shared by all three ingestion sources in `core/services/ingestion/`:

- **`local.py`** — copies a file already on the server's filesystem (`import_local_photo`), or bytes uploaded directly through the browser (`import_uploaded_photo`, which writes them into the inbox first, then delegates to `import_local_photo`).
- **`google_drive.py`** — downloads via the Drive API using a stored, Fernet-encrypted OAuth refresh token (`core/services/oauth_tokens.py`).
- **`google_photos.py`** — Google deprecated broad library-listing scopes in March 2025, so this uses the Picker API: the user explicitly selects photos in a browser session, and the app downloads immediately once the session completes, because the returned `baseUrl` expires in ~60 minutes.

All three end up calling `images.generate_derivatives()` and `photos.create_photo()`, so a photo's provenance (`source_type`) is the only thing that differs downstream — everything else (derivatives, EXIF, dedup-by-checksum, short_code assignment) is identical regardless of where the bytes came from.

Every source, including HEIC (the iPhone default — Pillow needs the `pillow_heif` plugin registered to open it at all, see `core/services/images.py`), gets the same three derivatives: `thumb` (~480px), `medium` (~1600px, always JPEG regardless of source format), and the untouched `original`. The frontend's Lightbox deliberately displays `medium`, not the raw original — no browser except Safari can render HEIC in an `<img>` tag, so showing the original directly would silently blank out for a large fraction of real uploads. A "Download original" link provides access to the exact uploaded bytes.

## Search

Two different mechanisms, deliberately not unified:

- **Posts** (`core/services/search.py::search_posts`) use the `search_vector` trigger above — real Postgres FTS with `pg_trgm` for fuzzy matching.
- **Photos** (`search_photos`) have no FTS column of their own (§7 only specs FTS for posts) — it's a simpler `ILIKE` match across camera metadata (make/model/lens), good enough for "find the photo I shot with the 35mm."

A nullable `embedding vector` column is a documented, deliberately unbuilt extension point for future `pgvector` semantic search (§7/§12) — don't implement it, but don't design anything that blocks adding it later.

## MCP server

Runs as its own process/container (`backend/mcp_server/`), separate from the REST API, using **Streamable HTTP** transport rather than stdio — Claude Desktop supports both, but ChatGPT's MCP client cannot spawn a local stdio process, so one HTTP server serves both clients. See `docs/MCP_SETUP.md` for the two deployment modes (localhost for Claude Desktop, tunnel for ChatGPT/remote).

Auth is a single static bearer token (`mcp_server/auth.py`) — sufficient for personal, single-user use behind a tunnel you control. The middleware is written as one seam so it can be swapped for OAuth 2.1 later without touching `tools.py` or `resources.py`.

The `photo://{id}` resource (`mcp_server/resources.py`) needed a workaround: FastMCP's `@mcp.resource()` decorator only supports one static MIME type per resource template, but a photo library spans JPEG/PNG/HEIC/etc. The module registers the resource normally for discovery, then overrides the SDK's low-level `read_resource` handler to look up each photo's real MIME type per call. In practice this resource turned out not to be reliably fetchable from every MCP client's chat UI (resources are a separate, less-uniformly-implemented MCP capability than tool results) — `get_photo_image` (a tool returning `Image`/`ImageContent`, always the `medium` JPEG derivative rather than a possibly-HEIC original) is the one actually used for visual critique. The resource is left in place as a lower-level primitive, not removed.

**Photo library storage is a host bind mount, not a Docker-managed volume** (`infra/docker/docker-compose.prod.yml`'s `api`/`mcp` services mount `/Users/.../data/library` and `/Users/.../data/inbox` directly, not named volumes) — a deliberate choice so tools outside Docker entirely, notably Claude Desktop's own local filesystem access, can read a photo's `medium_path` straight off disk by an ordinary absolute path. This is what makes the "give the agent a real file path instead of piping image bytes through MCP" workflow possible at all: an MCP tool result has to survive the whole client rendering pipeline, but a local file read is a much more mature, uniformly-supported capability. The tradeoff is explicit and accepted: this only works when the MCP client runs on the same machine as the library (true for Claude Desktop here; would not be true for ChatGPT or any other remote client, which still need `get_photo_image`).

## Portability

`photos.storage_path` is always relative to the configured library root, never an absolute host path. That's the one invariant that makes `scripts/backup.sh`/`restore.sh` (pg_dump + tar of the photo library) sufficient to move the entire app to a new machine — see `docs/MOVING_TO_NEW_MACHINE.md`. Backup/restore operate on the bind-mounted host directory directly (a plain `tar`) rather than through `docker run -v` against a named volume, since there is no named volume for the library anymore.

## Frontend

React + TanStack Query talking to the REST API through a generated, typed client (`openapi-typescript` + `openapi-fetch` — `frontend/src/api/schema.d.ts` is generated from the backend's live OpenAPI schema via `backend/scripts/dump_openapi.py`, so frontend and backend can't drift silently). Tailwind v4 is CSS-first, so all design tokens (§6.1: Fraunces serif + Inter sans, warm off-white/near-black palette, terracotta accent) live directly in `frontend/src/index.css`'s `@theme` block rather than a separate `tailwind.config.ts` or `styles/tokens.css` file.
