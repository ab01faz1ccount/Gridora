#!/bin/bash
# Exercises backup.sh and restore.sh for real against a scratch database and scratch folders.
# Needs: psql, createdb, dropdb, pg_dump, pg_restore, rsync, and PGHOST/PGUSER/PGPASSWORD set for
# a user that can create databases.   Usage:  ./scripts/test-backup-restore.sh
set -uo pipefail
HERE="$(cd "$(dirname "$0")/../backup" && pwd)"
T="$(mktemp -d)"; export DATA_DIR="$T/data" BACKUP_DIR="$T/backups" PGDATABASE=gridora_backup_test
trap 'dropdb --if-exists "$PGDATABASE" 2>/dev/null; rm -rf "$T"' EXIT
fails=0
ok()   { echo "  ok   $1"; }
bad()  { echo "  FAIL $1"; fails=$((fails + 1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1"; fi; }

dropdb --if-exists "$PGDATABASE"; createdb "$PGDATABASE"
psql -q -c "create table files (id serial primary key, storage_key text not null)"
mkdir -p "$DATA_DIR/users/u1/original" "$DATA_DIR/quarantine"
for i in 1 2 3; do
  printf 'content %s\n' "$i" > "$DATA_DIR/users/u1/original/f$i.csv"
  psql -q -c "insert into files (storage_key) values ('users/u1/original/f$i.csv')"
done
echo "half-received upload" > "$DATA_DIR/quarantine/partial"

echo "== backup"
"$HERE/backup.sh" > "$T/b1.log" 2>&1; check "first backup exits 0" '[ $? -eq 0 ]'
DUMP="$(ls "$BACKUP_DIR"/db/*.dump | head -n1)"; SNAP="$(ls -d "$BACKUP_DIR"/files/2* | head -n1)"
check "dump and snapshot exist" '[ -f "$DUMP" ] && [ -d "$SNAP" ]'
check "manifest written with checksum" 'grep -q "^dump_sha256=" "$BACKUP_DIR"/MANIFEST-*.txt'
check "quarantine is NOT in the backup" '[ ! -e "$SNAP/quarantine" ]'
check "stored files are in the snapshot" '[ "$(find "$SNAP/users" -type f | wc -l)" -eq 3 ]'
sleep 1; printf 'content 4\n' > "$DATA_DIR/users/u1/original/f4.csv"
psql -q -c "insert into files (storage_key) values ('users/u1/original/f4.csv')"
"$HERE/backup.sh" > "$T/b2.log" 2>&1; check "second backup exits 0" '[ $? -eq 0 ]'
SNAP2="$(ls -d "$BACKUP_DIR"/files/2* | tail -n1)"
check "unchanged files are hard-linked, not copied again" \
  '[ "$(stat -c %i "$SNAP/users/u1/original/f1.csv")" = "$(stat -c %i "$SNAP2/users/u1/original/f1.csv")" ]'
DUMP2="$(ls "$BACKUP_DIR"/db/*.dump | tail -n1)"

echo "== disaster, then restore"
psql -q -c "delete from files"; rm -rf "$DATA_DIR"/users
"$HERE/restore.sh" > "$T/r0.log" 2>&1; check "restore refuses without --yes" '[ $? -eq 2 ]'
"$HERE/restore.sh" --yes "$DUMP2" "$SNAP2" > "$T/r1.log" 2>&1; rc=$?
check "restore exits 0" '[ $rc -eq 0 ]'
check "database rows are back" '[ "$(psql -At -c "select count(*) from files")" = 4 ]'
check "file bytes are back and identical" '[ "$(cat "$DATA_DIR/users/u1/original/f4.csv")" = "content 4" ]'
check "restore says OK" 'grep -q "restore OK" "$T/r1.log"'

echo "== restore refuses bad input"
cp "$DUMP2" "$T/tampered.dump"; mkdir -p "$T/x/db"; cp "$DUMP2" "$T/x/db/$(basename "$DUMP2")"
cp "$BACKUP_DIR/MANIFEST-$(basename "$DUMP2" .dump | sed 's/^gridora-//').txt" "$T/x/"
printf 'X' | dd of="$T/x/db/$(basename "$DUMP2")" bs=1 seek=100 conv=notrunc 2>/dev/null
"$HERE/restore.sh" --yes "$T/x/db/$(basename "$DUMP2")" "$SNAP2" > "$T/r2.log" 2>&1
check "tampered dump is rejected by its checksum (exit 3)" '[ $? -eq 3 ] && grep -q "CHECKSUM MISMATCH" "$T/r2.log"'
rm -f "$SNAP2/users/u1/original/f2.csv"; rm -rf "$DATA_DIR"/users
"$HERE/restore.sh" --yes "$DUMP2" "$SNAP2" > "$T/r3.log" 2>&1
check "a file missing from the snapshot is reported and fails the restore (exit 4)" \
  '[ $? -eq 4 ] && grep -q "MISSING: users/u1/original/f2.csv" "$T/r3.log"'

echo "== restore into a read-only data folder changes nothing"
psql -q -c "insert into files (storage_key) values ('users/u1/original/marker')"
if [ "$(id -u)" -ne 0 ]; then chmod 500 "$DATA_DIR"; RO="$DATA_DIR"; else RO="$T/no-such-dir/data"; fi
DATA_DIR="$RO" "$HERE/restore.sh" --yes "$DUMP2" "$SNAP2" > "$T/r4.log" 2>&1; rc=$?
chmod 700 "$DATA_DIR"
check "read-only data folder is refused (exit 2)" '[ $rc -eq 2 ] && grep -q "not writable" "$T/r4.log"'
check "database was not touched" '[ "$(psql -At -c "select count(*) from files")" = 5 ]'

echo "== retention"
# Age is the stamp in the name. Make the first backup look 30 days old by renaming it.
OLD="$(date -u -d '30 days ago' +%Y%m%dT%H%M%SZ)"; STAMP1="$(basename "$SNAP")"
mv "$DUMP" "$BACKUP_DIR/db/gridora-$OLD.dump"
mv "$SNAP" "$BACKUP_DIR/files/$OLD"
mv "$BACKUP_DIR/MANIFEST-$STAMP1.txt" "$BACKUP_DIR/MANIFEST-$OLD.txt"
# The data folder itself was not modified for months: recent snapshots inherit that mtime (rsync -a).
touch -d '90 days ago' "$DATA_DIR"
mkdir -p "$BACKUP_DIR/files/20000101T000000Z.partial"
"$HERE/backup.sh" > "$T/b3.log" 2>&1; check "third backup exits 0" '[ $? -eq 0 ]'
SNAP3="$(ls -d "$BACKUP_DIR"/files/2* | tail -n1)"
"$HERE/backup.sh" > "$T/b4.log" 2>&1; check "fourth backup exits 0" '[ $? -eq 0 ]'
check "old backups are pruned" \
  '[ ! -f "$BACKUP_DIR/db/gridora-$OLD.dump" ] && [ ! -d "$BACKUP_DIR/files/$OLD" ] && [ ! -f "$BACKUP_DIR/MANIFEST-$OLD.txt" ]'
check "recent backups are kept even when the data folder is old" \
  '[ -f "$DUMP2" ] && [ -d "$SNAP2" ] && [ -d "$SNAP3" ]'
check "interrupted leftovers are removed" '[ ! -e "$BACKUP_DIR/files/20000101T000000Z.partial" ]'
check "healthcheck is healthy after a success" '"$HERE/healthcheck.sh" >/dev/null'
touch -d '2 days ago' "$BACKUP_DIR/LAST_SUCCESS"
check "healthcheck is unhealthy when the last success is old" '! "$HERE/healthcheck.sh" >/dev/null'

echo; if [ "$fails" -eq 0 ]; then echo "BACKUP/RESTORE OK"; else echo "BACKUP/RESTORE FAILED: $fails"; exit 1; fi
