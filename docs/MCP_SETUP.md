# MCP server setup

The MCP server is a separate process/service from the REST API (`backend/mcp_server/`), using **Streamable HTTP** transport (not stdio) — see §5.1 of `instructions.md` for why: Claude Desktop supports remote HTTP MCP servers directly, and ChatGPT's MCP client cannot spawn a local stdio process at all, so one HTTP server serves both.

## Auth

v1 uses a single static bearer token (`MCP_API_TOKEN` in `.env`), checked by `mcp_server/auth.py`'s ASGI middleware in front of the MCP app. Every request must include:

```
Authorization: Bearer <MCP_API_TOKEN>
```

Requests without a matching header get a `401` before ever reaching the MCP session manager. This is a deliberate placeholder for personal, single-user use behind a tunnel you control — see the middleware's docstring for the OAuth 2.1 seam this leaves for later. Rotate the token by changing `MCP_API_TOKEN` in `.env` and restarting the service; there's no in-app rotation UI (see the note on this in the frontend Settings page, Phase 5).

## Running it

**Directly (fastest for local development):**

```bash
cd backend
uv run uvicorn mcp_server.main:app --host 0.0.0.0 --port 8787
```

**Via Docker Compose (dev mode — bind-mounts source, no Dockerfile needed yet):**

```bash
docker compose -f infra/docker/docker-compose.yml up mcp
```

Either way, the server listens on `http://localhost:8787/mcp`.

## Deployment mode 1 — Claude Desktop, same machine

No tunnel needed. Point Claude Desktop's remote MCP server config at:

```
http://localhost:8787/mcp
```

with the bearer token from your `.env`'s `MCP_API_TOKEN`. Claude Desktop will perform the standard MCP `initialize` handshake and then have access to all the tools in §5.3 (`list_photos`, `get_photo`, `search_photos`, `create_post`, `get_post`, `update_post`, `update_post_section`, `add_photos_to_post`, `add_tags`, `list_section_templates`, `create_section_template`, `search_posts`) and the `photo://{id}` resource.

**Verifying the connection manually** (useful before wiring up Claude Desktop, or if something seems wrong):

```bash
# Should be 401 — no token
curl -i -X POST http://localhost:8787/mcp -H "Content-Type: application/json" -d '{}'

# Should return the server's protocolVersion/capabilities
curl -X POST http://localhost:8787/mcp \
  -H "Authorization: Bearer $MCP_API_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"manual-test","version":"0.1"}}}'
```

## Deployment mode 2 — ChatGPT, or Claude on another device

ChatGPT's MCP client cannot reach `localhost` on your machine — it needs a real, reachable HTTPS URL. Expose the `mcp` service through a private tunnel you control:

- **Tailscale Funnel** — `tailscale funnel 8787` after joining the machine to your tailnet. Gives you an `https://<machine>.<tailnet>.ts.net` URL scoped to your own Tailscale ACLs.
- **cloudflared** — `cloudflared tunnel --url http://localhost:8787` for a quick ad-hoc tunnel, or a named tunnel for something more permanent.

**Never expose port 8787 directly to the open internet without a tunnel + the bearer token** — the token is the only thing standing between "your photo library" and "anyone on the internet's photo library."

A `docker-compose.tunnel.yml` overlay (off by default, added in Phase 6) will bundle one of these as an optional add-on service so the tunnel starts alongside `mcp` with a single flag.

## The `short_code` bridge, in MCP terms

Every photo has a 4-character `short_code` (e.g. `A1B2`). Tools that take a photo reference (`get_photo`, `add_photos_to_post`, `add_tags`) accept either the photo's UUID or its `short_code` — this is what lets a user say "use photo A1B2" in a chat after uploading it once, without the agent re-uploading the image bytes through MCP. See `core/services/photos.py::resolve_photo`.

## Contract tests

`backend/tests/mcp/` is the automated equivalent of the manual checks above: `test_tools.py` calls every tool via the SDK's in-memory client and asserts against the shared Pydantic schemas (so a schema change breaks REST and MCP identically, they can never silently diverge); `test_resources.py` verifies the `photo://{id}` resource returns the right bytes and mime type; `test_auth.py` verifies the bearer-token middleware against the real ASGI app. Run with `uv run pytest tests/mcp/`.
