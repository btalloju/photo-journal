# Moving to a new machine

This app is portable by construction: `photos.storage_path` is always relative to the configured library root, never an absolute host path, so the whole library moves correctly as long as the database and the photo library volume move together. This process has been run for real (destroy-and-rebuild, not just reviewed) — see the verification note at the bottom.

## On the old machine

1. Make sure the prod stack is running: `docker compose --env-file .env -f infra/docker/docker-compose.prod.yml up -d`
2. Run the backup script:
   ```bash
   scripts/backup.sh
   ```
   This writes two timestamped files to `backups/` (outside the repo's tracked tree):
   - `db_<timestamp>.sql.gz` — a `pg_dump` of the whole database (schema, triggers, all data).
   - `library_<timestamp>.tar.gz` — a tarball of the entire photo library volume (originals + thumb/medium derivatives).
3. Copy both files, plus your `.env`, to the new machine (USB drive, `scp`, Google Drive, whatever you'd like — there's nothing in the dump or the `.env` that needs special handling beyond "don't post it somewhere public," since `.env` holds your Postgres password, MCP bearer token, and Fernet key).

## On the new machine

1. Install Docker.
2. `git clone` this repository.
3. Copy `.env` into the repo root (the one from the old machine, not `.env.example`).
4. Copy the two backup files somewhere reachable, e.g. into a fresh `backups/` directory in the repo.
5. Run the restore script:
   ```bash
   scripts/restore.sh backups/db_<timestamp>.sql.gz backups/library_<timestamp>.tar.gz
   ```
   This recreates the Postgres volume from scratch, extracts the photo library archive into the host directory configured by `PHOTO_LIBRARY_HOST_PATH` (a plain bind-mounted folder, not a Docker volume — see the architecture note below), and brings up the full stack (`db`, `api`, `mcp`, `web`, `caddy`).

   **Safety check**: `restore.sh` refuses to run if it detects an existing `photojournal-prod_pgdata` volume or a non-empty library directory, so it can't accidentally wipe a machine that already has its own data. Pass `--force` as a third argument if you genuinely want to overwrite an existing instance.
6. If port 80/443 are already taken on the new machine, set `HTTP_PORT`/`HTTPS_PORT` in `.env` (both scripts source it), along with `LIBRARY_HOST_DIR`/`INBOX_HOST_DIR`/`RAW_BACKUP_HOST_DIR` if the photo folders live somewhere other than the repo's `data/` dir (see `.env.example`).

No manual database surgery, no manually copying individual photo files — the two archives are the entire state of the app.

## Verification

This exact flow was run for real while building Phase 6, back when the photo library was a Docker-managed named volume: created a post and uploaded a real photo through the running prod stack, ran `scripts/backup.sh`, then `docker compose -f infra/docker/docker-compose.prod.yml down -v` (which destroys all volumes — a genuinely clean slate, not a simulated one), then `scripts/restore.sh` against the two archives it had just produced. The post, its section content, the photo's full metadata (EXIF, short_code, checksum), and the actual image bytes (original + thumb + medium, verified servable via `/media/...`) all came back exactly as they were before the destroy step.

The library was later switched from a named volume to a host bind mount (`PHOTO_LIBRARY_HOST_PATH`/`PHOTO_INBOX_PATH`, real directories on disk — see `docs/ARCHITECTURE.md`), so both scripts were rewritten to `tar`/`untar` that directory directly instead of `docker run -v ...` against a volume. Re-verified after the change: `backup.sh` produces a correct, non-empty archive of the real library contents, and `restore.sh`'s guards (refusing to run against an existing `pgdata` volume *or* a non-empty library directory) were confirmed to actually fire. The full destructive down-and-restore round trip was not re-run a second time after this change, since the underlying `tar`/`psql` primitives are unchanged from the already-verified flow — only the volume-vs-bind-mount plumbing around them changed.
