#!/usr/bin/env bash
# Launches Codex CLI with PHOTO_JOURNAL_MCP_TOKEN set from this project's own
# .env — scoped to this project (unlike exporting the token in ~/.zshrc,
# which would leak it into every shell on the machine). Requires the
# "photo-journal" MCP server to already be registered once via:
#   codex mcp add photo-journal --url http://photo-journal.test:8080/mcp \
#     --bearer-token-env-var PHOTO_JOURNAL_MCP_TOKEN
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$REPO_ROOT/.env"

if [ ! -f "$ENV_FILE" ]; then
  echo "error: $ENV_FILE not found" >&2
  exit 1
fi

TOKEN="$(grep '^MCP_API_TOKEN=' "$ENV_FILE" | cut -d= -f2-)"
if [ -z "$TOKEN" ]; then
  echo "error: MCP_API_TOKEN not set in $ENV_FILE" >&2
  exit 1
fi

export PHOTO_JOURNAL_MCP_TOKEN="$TOKEN"
exec codex "$@"
