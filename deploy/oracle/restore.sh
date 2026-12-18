#!/usr/bin/env bash
# Guarded SQLite restore for the Oracle VM. Practice with fake data first.
# Run from any directory as: sudo bash /opt/school-hiring/deploy/oracle/restore.sh BACKUP.db
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
EXPECTED_ROOT="/opt/school-hiring"
BACKUP_DIR="/var/backups/school-hiring"

if [[ "$ROOT" != "$EXPECTED_ROOT" ]]; then
    echo "Place the project at $EXPECTED_ROOT before running this restore." >&2
    exit 2
fi
if (( EUID != 0 )); then
    echo "Run this script with sudo; it stops web/worker and preserves file ownership." >&2
    exit 2
fi
if [[ $# -ne 1 ]]; then
    echo "Usage: sudo bash deploy/oracle/restore.sh /path/to/verified-backup.db" >&2
    exit 2
fi
if [[ ! -f "$1" || -L "$1" ]]; then
    echo "Backup must be an existing regular file, not a symlink: $1" >&2
    exit 2
fi
for command in docker python3 realpath; do
    if ! command -v "$command" >/dev/null 2>&1; then
        echo "Required command is missing: $command" >&2
        exit 2
    fi
done
if [[ ! -f "$ROOT/.env" || ! -f "$ROOT/compose.oracle.yaml" ]]; then
    echo "Oracle project files are missing under $ROOT." >&2
    exit 2
fi

source_backup="$(realpath -e -- "$1")"
COMPOSE=(docker compose --env-file "$ROOT/.env" -f "$ROOT/compose.oracle.yaml")
python3 "$ROOT/deploy/oracle/validate_env.py" "$ROOT/.env"
if [[ -z "$("${COMPOSE[@]}" ps --all -q web)" ]]; then
    echo "The web container does not exist. Run bootstrap.sh first; do not create a new volume." >&2
    exit 2
fi

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
work="$(mktemp -d "$BACKUP_DIR/.restore-work-XXXXXXXX")"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)-$$"
safety_backup="$BACKUP_DIR/pre-restore-$timestamp.db"
safety_remote="/data/.school-hiring-pre-restore-$timestamp.db"
staged_remote="/data/.school-hiring-restore-input-$timestamp.db"
stopped=false
replacement_started=false
safety_ready=false
succeeded=false

cleanup_remote() {
    local path="${1:-}"
    if [[ -n "$path" ]]; then
        "${COMPOSE[@]}" run --rm --no-deps --user root web \
            rm -f -- "$path" >/dev/null 2>&1 || true
    fi
}

cleanup() {
    status=$?
    rm -f -- "$work/input.db" "$work/safety.db" 2>/dev/null || true
    rmdir -- "$work" 2>/dev/null || true
    cleanup_remote "$staged_remote"
    cleanup_remote "$safety_remote"

    if [[ "$succeeded" != true && "$stopped" == true ]]; then
        if [[ "$replacement_started" == true ]]; then
            "${COMPOSE[@]}" stop web worker >/dev/null 2>&1 || true
            echo "Restore did not complete. web/worker are intentionally stopped." >&2
            if [[ "$safety_ready" == true ]]; then
                echo "The previous database safety copy is: $safety_backup" >&2
                echo "Do not delete it. Review the error before attempting another restore." >&2
            fi
        else
            # The target was not replaced, so reconcile the previous services.
            "${COMPOSE[@]}" up -d web worker >/dev/null 2>&1 || true
            echo "Restore stopped before replacement; the previous database was not replaced." >&2
        fi
    fi
    return "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Snapshot and verify the exact bytes that will be restored. The source backup
# is never modified, and the private work directory is outside the web root.
cp -- "$source_backup" "$work/input.db"
chmod 600 "$work/input.db"
python3 "$ROOT/deploy/oracle/restore_db.py" check "$work/input.db"

printf '\nWARNING: this replaces the current database and briefly interrupts the site.\n'
printf 'Backup: %s\n' "$source_backup"
printf 'A safety copy of the current database will be kept in %s.\n' "$BACKUP_DIR"
printf 'Type RESTORE (in capitals) to continue: '
read -r confirmation
if [[ "$confirmation" != "RESTORE" ]]; then
    echo "Confirmation did not match; nothing was changed." >&2
    exit 2
fi

# Stop every application writer. Caddy may remain up and will temporarily
# return 502; the backup timer merely fails safely if it overlaps this window.
stopped=true
"${COMPOSE[@]}" stop web worker

# Back up the stopped current database through SQLite's online backup API so
# any SQLite sidecar state is included. Copy it to the host before replacement.
"${COMPOSE[@]}" run --rm --no-deps web \
    flask --app school_hiring backup-db --output "$safety_remote"
"${COMPOSE[@]}" cp "web:$safety_remote" "$work/safety.db"
python3 "$ROOT/deploy/oracle/restore_db.py" check "$work/safety.db" --integrity-only
chmod 600 "$work/safety.db"
if [[ -e "$safety_backup" ]]; then
    echo "Refusing to overwrite safety copy: $safety_backup" >&2
    exit 1
fi
mv -n -- "$work/safety.db" "$safety_backup"
if [[ -e "$work/safety.db" ]]; then
    echo "Refusing to overwrite safety copy: $safety_backup" >&2
    exit 1
fi
safety_ready=true
"${COMPOSE[@]}" run --rm --no-deps --user root web rm -f -- "$safety_remote"
safety_remote=""

# Copy the verified input into the private Docker volume. Every one-off
# container is non-public and removed automatically. First make the staged file
# accessible to the unprivileged application user.
"${COMPOSE[@]}" cp "$work/input.db" "web:$staged_remote"
"${COMPOSE[@]}" run --rm --no-deps --user root web \
    sh -c 'chown app:app "$1" && chmod 600 "$1"' sh "$staged_remote"

# Migrate and validate only the staged copy. The preflight refuses the live
# filename, checks SQLAlchemy's actual path, and compares models/indexes/head.
# If anything fails here, the target has not been replaced and cleanup restarts
# the previous services.
"${COMPOSE[@]}" run --rm --no-deps \
    --env "DATABASE_URL=sqlite:///$staged_remote" \
    --volume "$ROOT/deploy/oracle/prepare_restore.py:/app/.school-hiring-prepare-restore.py:ro" \
    web python /app/.school-hiring-prepare-restore.py "$staged_remote"

# Only a fully prepared copy reaches this atomic replacement. Root in this
# short-lived container preserves the existing target's ownership and mode.
replacement_started=true
"${COMPOSE[@]}" run --rm --no-deps --user root \
    --volume "$ROOT/deploy/oracle/restore_db.py:/tmp/school-hiring-restore.py:ro" \
    web python /tmp/school-hiring-restore.py restore \
    "$staged_remote" /data/school_hiring.db --remove-source
"${COMPOSE[@]}" run --rm --no-deps --user root web rm -f -- "$staged_remote"
staged_remote=""

# Recheck the migrated target before opening the public service. A failure now
# leaves web/worker stopped and the independent safety copy untouched.
"${COMPOSE[@]}" run --rm --no-deps web flask --app school_hiring init-db
"${COMPOSE[@]}" up -d web worker

ready=false
for _attempt in {1..36}; do
    if "${COMPOSE[@]}" exec -T web python -c \
        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=3)" \
        >/dev/null 2>&1; then
        ready=true
        break
    fi
    sleep 5
done
if [[ "$ready" != true ]]; then
    echo "The restored web container did not become healthy." >&2
    "${COMPOSE[@]}" logs --no-color --tail=120 web || true
    exit 1
fi

succeeded=true
printf '\nRestore completed and the web health check passed.\n'
printf 'Previous database safety copy: %s\n' "$safety_backup"
printf 'Next: run bash deploy/oracle/smoke.sh YOUR_PUBLIC_HOSTNAME and test staff login.\n'
printf 'Copy the safety copy off-VM too; do not delete it until the drill is verified.\n'
