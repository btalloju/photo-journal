from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from core.config import get_settings
from mcp_server.auth import BearerAuthMiddleware
from mcp_server.resources import register_resources
from mcp_server.tools import register_tools

# FastMCP only auto-enables DNS-rebinding protection (allowing localhost/127.0.0.1
# variants) when `transport_security` is left as None — passing our own value here
# to add MCP_ALLOWED_HOSTS means we must also carry those localhost defaults
# forward ourselves, or direct localhost access would stop working instead.
_extra_hosts = [h.strip() for h in get_settings().mcp_allowed_hosts.split(",") if h.strip()]
_transport_security = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*", *_extra_hosts],
    allowed_origins=[
        "http://127.0.0.1:*",
        "http://localhost:*",
        "http://[::1]:*",
        *(f"http://{h}" for h in _extra_hosts),
        *(f"https://{h}" for h in _extra_hosts),
    ],
)

mcp = FastMCP("Photo Journal", transport_security=_transport_security)

register_tools(mcp)
register_resources(mcp)

# Runs as its own container/service (§5.1) on a dedicated port, fronted by the
# bearer-token middleware — see docs/MCP_SETUP.md for the two deployment modes
# (localhost for Claude Desktop, tunnel for ChatGPT/remote).
app = BearerAuthMiddleware(mcp.streamable_http_app())
