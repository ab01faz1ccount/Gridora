#!/bin/sh
# Unhealthy when the last successful backup is older than 26 hours (or there is none), so that a failing
# backup shows in `docker compose ps` instead of only in the logs.
f="${BACKUP_DIR:-/backups}/LAST_SUCCESS"
[ -f "$f" ] || { echo "no successful backup yet"; exit 1; }
age=$(($(date +%s) - $(stat -c %Y "$f")))
[ "$age" -lt 93600 ] || { echo "last successful backup is $((age / 3600)) hours old"; exit 1; }
