from httpx import ASGITransport, AsyncClient
from starlette.testclient import TestClient

from core.config import get_settings
from mcp_server.main import app


async def test_missing_bearer_token_is_rejected() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/mcp", json={})
    assert resp.status_code == 401


async def test_wrong_bearer_token_is_rejected() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/mcp", json={}, headers={"Authorization": "Bearer wrong-token"}
        )
    assert resp.status_code == 401


def test_correct_bearer_token_passes_auth_layer() -> None:
    """Doesn't assert a full MCP handshake succeeds (that needs the SSE/streaming
    protocol, exercised via the in-memory client in test_tools.py) — only that the
    auth middleware lets a correctly authenticated request through to the app below,
    rather than returning 401. Uses Starlette's TestClient (not httpx directly) since
    the underlying session manager needs the app's lifespan started, which TestClient
    handles as a context manager; a bare ASGITransport does not."""
    token = get_settings().mcp_api_token
    with TestClient(app) as client:
        resp = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json, text/event-stream",
            },
        )
    assert resp.status_code != 401
