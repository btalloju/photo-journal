"""Service-layer contract for backend/core/services/*.

Every service function:
  - takes an `AsyncSession` as its first argument (never a FastAPI `Request`/
    `Depends` object, never an MCP `Context`), so both `backend/api/routers/*`
    and `backend/mcp_server/tools.py` can call the exact same function.
  - accepts and returns only `backend.core.schemas` Pydantic models, never raw
    ORM objects or dicts, so both callers get identical validation and never
    hit a lazy-load-after-session-close bug from a returned ORM instance.
  - commits its own transaction. Callers just open a session (via
    `core.db.get_session` for the API, `mcp_server.db.session_scope` for MCP)
    and close it; they never call `session.commit()` themselves.

Do not duplicate business logic in `api/routers/*` or `mcp_server/tools.py` —
those layers only translate transport-specific request/response shapes into
calls against this package.
"""
