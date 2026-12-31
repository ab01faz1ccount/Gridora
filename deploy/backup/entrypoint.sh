#!/bin/sh
# Runs backup.sh every day at BACKUP_AT (HH:MM, in the time zone TZ, UTC by default).
set -eu
# `docker compose run --rm restore restore.sh --yes ...` passes the command as arguments: run it instead of waiting for
# the next daily backup (without this the restore command in the runbook never returned).
if [ "$#" -gt 0 ]; then exec "$@"; fi
AT="${BACKUP_AT:-02:30}"
echo "backup service: daily at ${AT} (${TZ:-UTC}), keep ${BACKUP_KEEP_DAYS:-14} days"
run() { backup.sh || echo "BACKUP FAILED (see above)" >&2; }
# A new installation has no backup until the first scheduled time: make one now.
[ -f "${BACKUP_DIR:-/backups}/LAST_SUCCESS" ] || run
while true; do
  now=$(date +%s)
  target=$(date -d "$(date +%Y-%m-%d) ${AT}" +%s 2>/dev/null || date -d "${AT}" +%s)
  [ "$target" -le "$now" ] && target=$((target + 86400))
  sleep $((target - now))
  run
done
