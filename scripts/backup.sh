#!/usr/bin/env bash
# Backs up the Postgres database and the photo library volume to timestamped
# archives in backups/ (outside the repo's tracked tree — see .gitignore).
# Usage: scripts/backup.sh
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

COMPOSE_FILE="${COMPOSE_FILE:-infra/docker/docker-compose.prod.yml}"
PROJECT_NAME="${PROJECT_NAME:-photojournal-prod}"
BACKUP_DIR="${BACKUP_DIR:-backups}"
TIMESTAMP="$(date +%Y%m%d%H%M%S)"

mkdir -p "$BACKUP_DIR"

set -a
# shellcheck disable=SC1091
[ -f .env ] && source .env
set +a

DB_DUMP="$BACKUP_DIR/db_${TIMESTAMP}.sql.gz"
LIBRARY_ARCHIVE="$BACKUP_DIR/library_${TIMESTAMP}.tar.gz"

echo "==> Dumping database to $DB_DUMP"
docker compose -f "$COMPOSE_FILE" exec -T db \
  pg_dump -U "${POSTGRES_USER:-photojournal}" "${POSTGRES_DB:-photojournal}" \
  | gzip > "$DB_DUMP"

echo "==> Archiving photo library to $LIBRARY_ARCHIVE"
# The library is a plain host directory (bind-mounted, not a Docker volume) —
# tools outside Docker (Claude Desktop's local file access, Finder) can reach
# it directly, which is also why a plain tar works here instead of docker run.
# The library dir the prod compose actually bind-mounts: LIBRARY_HOST_DIR is
# absolute or relative to infra/docker/ (see docker-compose.prod.yml).
LIBRARY_HOST_DIR="${LIBRARY_HOST_DIR:-../../data/library}"
case "$LIBRARY_HOST_DIR" in
  /*) LIBRARY_HOST_PATH="$LIBRARY_HOST_DIR" ;;
  *) LIBRARY_HOST_PATH="infra/docker/$LIBRARY_HOST_DIR" ;;
esac
tar czf "$LIBRARY_ARCHIVE" -C "$LIBRARY_HOST_PATH" .

echo "==> Done:"
echo "    $DB_DUMP"
echo "    $LIBRARY_ARCHIVE"
