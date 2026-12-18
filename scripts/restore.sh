#!/usr/bin/env bash
# Restores a database dump + photo library archive produced by backup.sh, onto
# a fresh machine/setup. Usage:
#   scripts/restore.sh <db_dump.sql.gz> <library_archive.tar.gz> [--force]
#
# Refuses to run against volumes that already exist unless --force is passed —
# this is meant for "moving to a new machine" (see docs/MOVING_TO_NEW_MACHINE.md),
# not for merging a backup into an already-populated instance.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ $# -lt 2 ]; then
  echo "Usage: $0 <db_dump.sql.gz> <library_archive.tar.gz> [--force]" >&2
  exit 1
fi

DB_DUMP="$1"
LIBRARY_ARCHIVE="$2"
FORCE="${3:-}"
COMPOSE_FILE="${COMPOSE_FILE:-infra/docker/docker-compose.prod.yml}"
PROJECT_NAME="${PROJECT_NAME:-photojournal-prod}"

set -a
# shellcheck disable=SC1091
[ -f .env ] && source .env
set +a

# The library dir the prod compose actually bind-mounts: LIBRARY_HOST_DIR is
# absolute or relative to infra/docker/ (see docker-compose.prod.yml).
LIBRARY_HOST_DIR="${LIBRARY_HOST_DIR:-../../data/library}"
case "$LIBRARY_HOST_DIR" in
  /*) LIBRARY_HOST_PATH="$LIBRARY_HOST_DIR" ;;
  *) LIBRARY_HOST_PATH="infra/docker/$LIBRARY_HOST_DIR" ;;
esac

if docker volume inspect "${PROJECT_NAME}_pgdata" >/dev/null 2>&1 && [ "$FORCE" != "--force" ]; then
  echo "Volume ${PROJECT_NAME}_pgdata already exists." >&2
  echo "This script is for restoring onto a fresh setup — it does not merge into" >&2
  echo "an already-populated instance. Pass --force to wipe and restore anyway." >&2
  exit 1
fi
if [ -n "$(find "$LIBRARY_HOST_PATH" -mindepth 1 -print -quit 2>/dev/null)" ] && [ "$FORCE" != "--force" ]; then
  echo "$LIBRARY_HOST_PATH already has files in it." >&2
  echo "This script is for restoring onto a fresh setup. Pass --force to wipe and restore anyway." >&2
  exit 1
fi

echo "==> Recreating volumes"
docker compose -f "$COMPOSE_FILE" down -v 2>/dev/null || true
docker volume create "${PROJECT_NAME}_pgdata" >/dev/null
rm -rf "${LIBRARY_HOST_PATH:?}"/*
mkdir -p "$LIBRARY_HOST_PATH"

echo "==> Starting db"
docker compose -f "$COMPOSE_FILE" up -d db
echo "==> Waiting for db to be healthy"
until [ "$(docker inspect -f '{{.State.Health.Status}}' "${PROJECT_NAME}-db-1" 2>/dev/null)" = "healthy" ]; do
  sleep 2
done

echo "==> Restoring database from $DB_DUMP"
gunzip -c "$DB_DUMP" | docker compose -f "$COMPOSE_FILE" exec -T db \
  psql -U "${POSTGRES_USER:-photojournal}" "${POSTGRES_DB:-photojournal}"

echo "==> Restoring photo library from $LIBRARY_ARCHIVE"
# The library is a plain host directory (bind-mounted, not a Docker volume) —
# a plain tar extraction works here instead of docker run.
tar xzf "$LIBRARY_ARCHIVE" -C "$LIBRARY_HOST_PATH"

echo "==> Starting the rest of the stack"
docker compose -f "$COMPOSE_FILE" up -d

echo "==> Restore complete."
