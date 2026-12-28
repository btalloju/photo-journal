# Photo Journal

A self-hosted, local-first web app for tracking your photography progress over time.

You import photos into a library (from local disk, Google Drive or Google Photos). Then you
ask an AI agent such as Claude or ChatGPT to critique them. The agent writes its critiques,
ratings, tags and posts straight into the app through an MCP server. You use the web app to
browse, edit and search everything.

- **Library**: a grid of every photo, sortable and filterable, with a lightbox and camera metadata.
  Each photo gets a short code (e.g. `A1B2`), so you can tell an agent "critique photo A1B2"
  without uploading the image again.
- **Posts**: groups of photos with configurable Markdown sections (notes, tips, an AI-written
  summary) and tags.
- **Search**: Postgres full-text search across post titles, sections and tags.
- **Wrapped**: a full-screen look back at each year (busiest month, favourite light, gear,
  ratings, top five photos), ending in a summary card you can save as a picture.
- **MCP server**: tools for listing, viewing, critiquing, rating and tagging photos and for
  building posts, served over Streamable HTTP with a bearer token.
- **Formats**: JPEG, PNG, HEIC/HEIF and camera RAW (`.raf`, `.cr3`, `.nef`, `.arw`, `.dng`, …).
  The original file is always kept byte-for-byte; thumbnails and previews are generated alongside it.

It is a single-user app meant to run on your own machine or local network. There are no
accounts.

## Stack

FastAPI + SQLAlchemy + Postgres 16 (backend, `uv`), React + Vite + Tailwind v4 + TanStack
Query (frontend), the official MCP Python SDK, Docker Compose and Caddy.
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) explains how it fits together.

## Running it

### Production-style (everything in Docker)

```bash
cp .env.example .env   # then set POSTGRES_PASSWORD, MCP_API_TOKEN, FERNET_KEY
docker compose --env-file .env -f infra/docker/docker-compose.prod.yml up -d --build
```

This builds and starts Postgres, the API, the MCP server, the web app and Caddy, and applies
database migrations automatically. Caddy serves everything on one port under
`http://photo-journal.test`, so add this line to `/etc/hosts`:

```
127.0.0.1 photo-journal.test
```

Run Compose with `--env-file .env`. Without it, Compose ignores the repo-root `.env`. Photos
are stored in the repo's `data/` folder by default. Set `LIBRARY_HOST_DIR`, `INBOX_HOST_DIR`
and `RAW_BACKUP_HOST_DIR` in `.env` to keep them somewhere else, and `HTTP_PORT`/`HTTPS_PORT`
if ports 80/443 are taken.

### Development

```bash
docker compose -f infra/docker/docker-compose.yml up db     # Postgres
cd backend && uv sync && uv run alembic upgrade head
uv run uvicorn api.main:app --reload                       # API on :8000
cd ../frontend && npm install && npm run dev               # web app on :5173
```

## Connecting an AI agent (MCP)

Point your MCP client at the `/mcp` endpoint with `Authorization: Bearer <MCP_API_TOKEN>`.
[`docs/MCP_SETUP.md`](docs/MCP_SETUP.md) covers Claude Desktop on the same machine,
ChatGPT through a tunnel, and a curl recipe for checking the connection.
[`AGENTS.md`](AGENTS.md) is the guide agents follow when writing critiques.

## Tests

```bash
cd backend && uv run pytest        # needs Docker: integration tests use a real Postgres via testcontainers
cd frontend && npm run test -- --run
```

CI (`.github/workflows/ci.yml`) also runs ruff, mypy, eslint, `tsc` and a production build.

## Backups and moving machines

`scripts/backup.sh` writes a database dump and a tarball of the photo library to `backups/`.
`scripts/restore.sh` restores both on a new machine. See
[`docs/MOVING_TO_NEW_MACHINE.md`](docs/MOVING_TO_NEW_MACHINE.md).

## Project docs

- [`instructions.md`](instructions.md): the original product spec and phased build plan
- [`CLAUDE.md`](CLAUDE.md): working notes and gotchas for AI coding agents working on this repo
