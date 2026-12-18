#!/usr/bin/env bash
# Create an app-consistent SQLite backup, verify it, and retain a bounded set.
# Run manually with sudo, or use the supplied systemd timer on the Oracle VM.
set -euo pipefail
umask 077

ROOT="${SCHOOL_HIRING_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/school-hiring}"
BACKUP_KEEP="${BACKUP_KEEP:-14}"
COMPOSE=(docker compose --env-file "$ROOT/.env" -f "$ROOT/compose.oracle.yaml")

if [[ ! "$BACKUP_KEEP" =~ ^[1-9][0-9]*$ ]]; then
    echo "BACKUP_KEEP must be a positive integer." >&2
    exit 2
fi
if [[ ! -f "$ROOT/.env" || ! -f "$ROOT/compose.oracle.yaml" ]]; then
    echo "Oracle project files are missing under $ROOT." >&2
    exit 2
fi
if ! command -v docker >/dev/null 2>&1 || ! command -v python3 >/dev/null 2>&1; then
    echo "docker and python3 are required on the VM." >&2
    exit 2
fi

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)-$$"
remote="/tmp/school-hiring-$timestamp.db"
temporary="$BACKUP_DIR/.school-hiring-$timestamp.db.tmp"
final="$BACKUP_DIR/school-hiring-$timestamp.db"

cleanup() {
    rm -f -- "$temporary"
    if [[ -n "${remote:-}" ]]; then
        "${COMPOSE[@]}" exec -T web rm -f -- "$remote" >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT

# The Flask backup command uses SQLite's online backup API. The temporary
# container path is copied to the host before being atomically renamed.
"${COMPOSE[@]}" exec -T web flask --app school_hiring backup-db --output "$remote"
"${COMPOSE[@]}" cp "web:$remote" "$temporary"
"${COMPOSE[@]}" exec -T web rm -f -- "$remote"
remote=""

python3 - "$temporary" <<'PY'
import sqlite3
import sys

connection = sqlite3.connect(sys.argv[1])
try:
    rows = connection.execute("PRAGMA integrity_check").fetchall()
finally:
    connection.close()
if not rows or any(row[0] != "ok" for row in rows):
    raise SystemExit("SQLite integrity_check failed; backup was not retained")
PY

chmod 600 "$temporary"
if [[ -e "$final" ]]; then
    echo "Refusing to overwrite an existing backup: $final" >&2
    exit 1
fi
mv -n -- "$temporary" "$final"
if [[ -e "$temporary" ]]; then
    echo "Refusing to overwrite an existing backup: $final" >&2
    exit 1
fi

# Optional off-VM copy. Configure rclone separately; never put its credentials
# in this repository or in chat. A local backup alone is not disaster recovery.
if [[ -n "${BACKUP_RCLONE_REMOTE:-}" ]]; then
    if ! command -v rclone >/dev/null 2>&1; then
        echo "BACKUP_RCLONE_REMOTE is set but rclone is not installed." >&2
        exit 2
    fi
    rclone copyto "$final" "${BACKUP_RCLONE_REMOTE%/}/$(basename "$final")"
fi

# Delete only our timestamped backups, never unrelated files in BACKUP_DIR.
mapfile -t backups < <(
    find "$BACKUP_DIR" -maxdepth 1 -type f -name 'school-hiring-*.db' -printf '%T@ %p\n' \
        | sort -nr | cut -d' ' -f2-
)
for ((index = BACKUP_KEEP; index < ${#backups[@]}; index++)); do
    rm -f -- "${backups[$index]}"
done

off_vm_copy="not configured"
if [[ -n "${BACKUP_RCLONE_REMOTE:-}" ]]; then
    off_vm_copy="configured"
fi
printf 'Verified backup created: %s\n' "$final"
printf 'Retention: %s backups; off-VM copy: %s\n' "$BACKUP_KEEP" "$off_vm_copy"
