from __future__ import annotations

import importlib.util
import sqlite3
import stat
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ORACLE = ROOT / "deploy" / "oracle"
SPEC = importlib.util.spec_from_file_location(
    "oracle_restore_db", ORACLE / "restore_db.py"
)
assert SPEC is not None and SPEC.loader is not None
restore_db = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(restore_db)


def create_database(path: Path, version: str, marker: str) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.execute("CREATE TABLE alembic_version (version_num TEXT NOT NULL)")
        connection.execute("INSERT INTO alembic_version VALUES (?)", (version,))
        connection.execute("CREATE TABLE school_settings (id INTEGER, marker TEXT)")
        connection.execute("INSERT INTO school_settings VALUES (1, ?)", (marker,))
        for table in ("staff_users", "vacancies", "candidates", "demos"):
            connection.execute(f"CREATE TABLE {table} (id INTEGER)")
        if version == "0002_application_outbox":
            connection.execute("CREATE TABLE notifications (id INTEGER)")
        connection.commit()
    finally:
        connection.close()


def marker(path: Path) -> str:
    connection = sqlite3.connect(path)
    try:
        return connection.execute("SELECT marker FROM school_settings").fetchone()[0]
    finally:
        connection.close()


def test_restore_verifies_and_atomically_replaces_database(tmp_path):
    source = tmp_path / "backup.db"
    target = tmp_path / "live.db"
    create_database(source, "0002_application_outbox", "from-backup")
    create_database(target, "0002_application_outbox", "current")
    target.chmod(0o640)

    version = restore_db.restore_database(source, target)

    assert version == "0002_application_outbox"
    assert marker(target) == "from-backup"
    assert marker(source) == "from-backup"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert not list(tmp_path.glob(".live.db.restore-*"))


def test_restore_can_remove_only_the_staged_source(tmp_path):
    source = tmp_path / "staged.db"
    target = tmp_path / "live.db"
    create_database(source, "0001_legacy_baseline", "baseline-backup")
    create_database(target, "0002_application_outbox", "current")

    version = restore_db.restore_database(source, target, remove_source=True)

    assert version == "0001_legacy_baseline"
    assert marker(target) == "baseline-backup"
    assert not source.exists()


def test_unknown_schema_is_rejected_without_changing_target(tmp_path):
    source = tmp_path / "future.db"
    target = tmp_path / "live.db"
    create_database(source, "9999_future_schema", "future")
    create_database(target, "0002_application_outbox", "current")
    original = target.read_bytes()

    with pytest.raises(restore_db.RestoreError, match="unknown or ambiguous"):
        restore_db.restore_database(source, target)

    assert target.read_bytes() == original
    assert marker(target) == "current"


def test_corrupt_backup_is_rejected_without_changing_target(tmp_path):
    source = tmp_path / "corrupt.db"
    target = tmp_path / "live.db"
    source.write_bytes(b"not a SQLite database")
    create_database(target, "0002_application_outbox", "current")
    original = target.read_bytes()

    with pytest.raises((restore_db.RestoreError, sqlite3.DatabaseError)):
        restore_db.restore_database(source, target)

    assert target.read_bytes() == original


def test_restore_refuses_to_replace_its_own_source(tmp_path):
    database = tmp_path / "live.db"
    create_database(database, "0002_application_outbox", "current")
    original = database.read_bytes()

    with pytest.raises(restore_db.RestoreError, match="different files"):
        restore_db.restore_database(database, database)

    assert database.read_bytes() == original


def test_restore_shell_wrapper_has_downtime_and_recovery_safeguards():
    script = (ORACLE / "restore.sh").read_text(encoding="utf-8")

    assert '"${COMPOSE[@]}" stop web worker' in script
    assert "flask --app school_hiring backup-db" in script
    assert '"${COMPOSE[@]}" run --rm --no-deps' in script
    assert "flask --app school_hiring init-db" in script
    assert '[[ "$confirmation" != "RESTORE" ]]' in script
    assert "pre-restore-" in script
    assert '--env "DATABASE_URL=sqlite:///$staged_remote"' in script
    assert ":/app/.school-hiring-prepare-restore.py:ro" in script
    assert "down -v" not in script
    assert "curl --insecure" not in script

    guide = (ROOT / "docs" / "ORACLE_CLOUD.md").read_text(encoding="utf-8")
    assert "deploy/oracle/restore.sh" in guide
    assert "type `RESTORE` in capitals" in guide
    assert "scp -i /path/to/your-private-key" in guide
    assert "sha256sum ./school-hiring-backup.db" in guide
