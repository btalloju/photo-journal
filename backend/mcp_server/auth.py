from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from core.config import get_settings


class BearerAuthMiddleware:
    """v1: a single static bearer token, good enough for personal use behind a
    tunnel the user controls (see docs/MCP_SETUP.md). v2 seam: swap this middleware
    for OAuth 2.1 bearer/DPoP validation without touching tools.py or resources.py —
    everything downstream only cares that the request already passed auth."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        auth_header = headers.get(b"authorization", b"").decode()
        expected = f"Bearer {get_settings().mcp_api_token}"

        if auth_header != expected:
            response = JSONResponse({"detail": "Unauthorized"}, status_code=401)
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
