#!/usr/bin/env python3
"""Verify and atomically restore the Oracle deployment's SQLite database.

The shell wrapper stops web/worker before calling the restore subcommand in a
short-lived, non-public container. This module uses only the standard library
so the same verification can run on the Ubuntu host before any downtime.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

REQUIRED_TABLES = {
    "alembic_version",
    "school_settings",
    "staff_users",
    "vacancies",
    "candidates",
    "demos",
}
# Newer/unknown schemas are rejected rather than silently downgraded. Review
# and update this allowlist together with future application migrations.
SUPPORTED_SCHEMA_VERSIONS = {"0001_legacy_baseline", "0002_application_outbox"}


class RestoreError(Exception):
    """A backup failed a safety check."""


def inspect_backup(path: Path, *, integrity_only: bool = False) -> str | None:
    """Return the schema version after read-only SQLite and schema checks."""
    if path.is_symlink() or not path.is_file():
        raise RestoreError(f"Backup is not a regular file: {path}")

    uri = path.resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        connection.execute("PRAGMA query_only = ON")
        rows = connection.execute("PRAGMA integrity_check").fetchall()
        if not rows or any(row[0] != "ok" for row in rows):
            raise RestoreError("SQLite integrity_check failed")
        if integrity_only:
            return None

        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        versions = []
        if "alembic_version" in tables:
            versions = [
                row[0]
                for row in connection.execute("SELECT version_num FROM alembic_version")
            ]
        if len(versions) != 1 or versions[0] not in SUPPORTED_SCHEMA_VERSIONS:
            raise RestoreError(
                "Backup has an unknown or ambiguous migration version; "
                "use the matching reviewed project revision instead"
            )
        required_tables = set(REQUIRED_TABLES)
        if versions[0] == "0002_application_outbox":
            required_tables.add("notifications")
        missing = sorted(required_tables - tables)
        if missing:
            raise RestoreError(
                "Backup is not a recognized school-hiring database; missing: "
                + ", ".join(missing)
            )
        return str(versions[0])
    finally:
        connection.close()


def _fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def restore_database(source: Path, target: Path, *, remove_source: bool = False) -> str:
    """Verify source, then atomically replace an existing target database."""
    version = inspect_backup(source)
    if target.is_symlink() or not target.is_file():
        raise RestoreError(f"Refusing to replace a missing or non-regular target: {target}")
    if source.resolve() == target.resolve() or source.samefile(target):
        raise RestoreError("Backup and live database must be different files")

    target_metadata = target.stat()
    if os.geteuid() != 0 and target_metadata.st_uid != os.geteuid():
        raise RestoreError("Run the restore as root in the one-off container so ownership is preserved")

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.restore-", dir=target.parent
    )
    temporary = Path(temporary_name)
    replaced = False
    try:
        with os.fdopen(descriptor, "wb") as destination, source.open("rb") as origin:
            shutil.copyfileobj(origin, destination, length=1024 * 1024)
            destination.flush()
            os.fsync(destination.fileno())
        inspect_backup(temporary)
        os.chmod(temporary, 0o600)
        if os.geteuid() == 0:
            os.chown(temporary, target_metadata.st_uid, target_metadata.st_gid)
        os.replace(temporary, target)
        replaced = True
        _fsync_directory(target.parent)
    finally:
        if not replaced and temporary.exists():
            temporary.unlink()

    if remove_source:
        try:
            source.unlink()
        except OSError as error:
            print(f"Warning: could not remove staged copy {source}: {error}", file=sys.stderr)
    return str(version)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    check_parser = subparsers.add_parser("check", help="verify a backup without changing it")
    check_parser.add_argument("path", type=Path)
    check_parser.add_argument(
        "--integrity-only",
        action="store_true",
        help="check SQLite integrity without requiring a known application schema",
    )

    restore_parser = subparsers.add_parser("restore", help="atomically replace a database")
    restore_parser.add_argument("source", type=Path)
    restore_parser.add_argument("target", type=Path)
    restore_parser.add_argument("--remove-source", action="store_true")
    args = parser.parse_args()

    try:
        if args.command == "check":
            version = inspect_backup(args.path, integrity_only=args.integrity_only)
            suffix = f"; schema {version}" if version else ""
            print(f"Backup verification passed{suffix}.")
        else:
            version = restore_database(
                args.source, args.target, remove_source=args.remove_source
            )
            print(f"Atomic restore completed from schema {version}; run migrations next.")
    except (OSError, sqlite3.Error, RestoreError) as error:
        print(f"Restore safety check failed: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
