# Runbook

## First start
1. `cp .env.example .env`, set `POSTGRES_PASSWORD` (letters/digits), the bootstrap admin, `chmod 600 .env`.
2. Put the certificate in `certs/` (TLS.md).
3. `docker compose up -d --build`; wait for `healthy`.
4. Run `scripts/smoke.sh`. Remove `GRIDORA_BOOTSTRAP_ADMIN_*` from `.env`; `docker compose up -d`.
5. More users: `docker compose exec api python -m gridora_api.cli create-user --username NAME --password-stdin`
   (add `--admin` for an admin; `reset-password` likewise, and it signs that user out). `list-users`, `disable-user --username NAME` (signs out, share links stop working) and `enable-user` are there too. There are no HTTP admin endpoints.

## Logs and health
- `docker compose logs -f api nginx`. The same request id (`X-Request-ID`) appears in nginx and API logs and in every error response.
- `docker compose ps` shows health. The API readiness detail: `docker compose exec api python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/readyz').read())"`.

## Backup
- Automatic: once on a new installation, then daily at `BACKUP_AT` (time zone `TZ`), keeping `BACKUP_KEEP_DAYS`.
  Manual: `docker compose exec backup backup.sh`.
- **Check it:** `docker compose ps` shows `backup` as `unhealthy` when the last successful backup is older than 26 hours.
  Nothing sends a notification: watch that column, or run the check from your monitoring.
- Layout: `db/gridora-<stamp>.dump`, `files/<stamp>/` (hard-linked snapshot), `MANIFEST-<stamp>.txt`, `LAST_SUCCESS`.
- **Move backups off this disk.** Set `BACKUP_PATH=/mnt/other-disk/gridora` in `.env`, after
  `mkdir -p` and `chown 10001:10001` on that folder, then `docker compose up -d`. The disk must support hard links.
  Backups are not encrypted: copy them elsewhere only over an encrypted channel to a place you trust.

## Restore (replaces the database)
```bash
docker compose stop nginx api
docker compose run --rm --no-deps restore restore.sh --yes /backups/db/gridora-<stamp>.dump /backups/files/<stamp>
docker compose up -d
```
Use the `restore` service: `backup` has read-only access to the files and the script refuses to start there.
The script verifies the dump's checksum, restores the database in one transaction, copies files in additively, and lists
any file the database references but is missing on disk (exit code 4). Then run `scripts/smoke.sh`.
**Practice a restore on a copy before you need it.**

## Upgrade
`git pull && docker compose up -d --build`. Migrations run at API start. Take a backup first. Downgrades are not supported.

## Limits to know
Memory and log sizes are capped in `docker-compose.yml` (`API_MEM_LIMIT`, `POSTGRES_MEM_LIMIT` in `.env`).
Single API process; open workbooks are kept in memory (default cap 8, `GRIDORA_MAX_OPEN_WORKBOOKS`); the stub engine reads CSV only.
