#!/bin/sh
# One backup = a Postgres dump + a hard-link snapshot of the stored files.
# Order: DATABASE FIRST, then files. Stored files are immutable and only ever added (deletes are
# user-requested), so every file the dump references is in the snapshot unless it was deleted in
# the seconds between the two steps; restore.sh reports any such file instead of hiding it.
# On success the stamp is written to LAST_SUCCESS (the container healthcheck reads its age).
set -eu
DATA_DIR="${DATA_DIR:-/data}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
DB_DIR="$BACKUP_DIR/db"; FILES_DIR="$BACKUP_DIR/files"

log() { echo "$(date -u +%FT%TZ) backup: $*"; }

mkdir -p "$DB_DIR" "$FILES_DIR"

# One backup at a time: a manual run during the daily one would otherwise remove its .partial files.
exec 9>"$BACKUP_DIR/.lock"
flock -n 9 || { echo "another backup is already running" >&2; exit 5; }

# Leftovers of an interrupted run: never usable, and they take disk space.
rm -rf "$DB_DIR"/*.partial "$FILES_DIR"/*.partial

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
while [ -e "$FILES_DIR/$STAMP" ]; do sleep 1; STAMP="$(date -u +%Y%m%dT%H%M%SZ)"; done

DUMP="$DB_DIR/gridora-$STAMP.dump"
log "dumping database to $(basename "$DUMP")"
pg_dump --format=custom --no-owner --file="$DUMP.partial"
mv "$DUMP.partial" "$DUMP"

PREV="$(ls -1d "$FILES_DIR"/2* 2>/dev/null | tail -n 1 || true)"
SNAP="$FILES_DIR/$STAMP"
log "snapshotting files from $DATA_DIR (${PREV:+hard-linking unchanged files against $(basename "$PREV")})"
mkdir -p "$SNAP.partial"
# quarantine/ holds half-received uploads: never part of a backup.
rsync -a --exclude 'quarantine/' ${PREV:+--link-dest="$PREV"} "$DATA_DIR"/ "$SNAP.partial"/
mv "$SNAP.partial" "$SNAP"

(
  cd "$BACKUP_DIR"
  {
    echo "created_utc=$STAMP"
    echo "dump=db/gridora-$STAMP.dump"
    echo "dump_sha256=$(sha256sum "db/gridora-$STAMP.dump" | cut -d' ' -f1)"
    echo "snapshot=files/$STAMP"
    echo "files_in_snapshot=$(find "files/$STAMP" -type f | wc -l | tr -d ' ')"
  } > "MANIFEST-$STAMP.txt"
)

# Retention: remove whole backups older than KEEP_DAYS. The age comes from the STAMP IN THE NAME, never
# from modification times: `rsync -a` gives a snapshot folder the mtime of the data folder, which can be
# months old, and pruning by mtime then deleted recent snapshots.
log "pruning backups older than $KEEP_DAYS days"
CUTOFF="$(date -u -d "@$(($(date +%s) - KEEP_DAYS * 86400))" +%Y%m%dT%H%M%SZ)"
for path in "$DB_DIR"/gridora-*.dump "$FILES_DIR"/* "$BACKUP_DIR"/MANIFEST-*.txt; do
  [ -e "$path" ] || continue
  old="$(basename "$path" | sed -n 's/.*\([0-9]\{8\}T[0-9]\{6\}Z\).*/\1/p')"
  [ -n "$old" ] && [ "$old" != "$STAMP" ] && [ "$old" \< "$CUTOFF" ] && rm -rf "$path"
done

echo "$STAMP" > "$BACKUP_DIR/LAST_SUCCESS"
log "done: $STAMP"
