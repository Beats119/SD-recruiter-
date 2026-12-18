from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT = ROOT / "deploy" / "oracle" / "prepare_restore.py"


def environment(database: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "production",
            "SECRET_KEY": "a" * 32,
            "DATABASE_URL": f"sqlite:///{database}",
            "AUTO_CREATE_DB": "false",
            "RATELIMIT_ENABLED": "false",
            "TRUST_PROXY_HEADERS": "false",
            "PYTHONPATH": str(ROOT),
        }
    )
    return env


def initialize(database: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "flask", "--app", "school_hiring", "init-db"],
        cwd=ROOT,
        env=environment(database),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def preflight(database: Path, argument: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(PREFLIGHT), str(argument)],
        cwd=ROOT,
        env=environment(database),
        capture_output=True,
        text=True,
        check=False,
    )


def test_preflight_migrates_and_validates_real_application_schema(tmp_path):
    database = tmp_path / "staged.db"
    initialize(database)

    result = preflight(database, database)

    assert result.returncode == 0, result.stderr
    assert "live database has not been replaced" in result.stdout


def test_preflight_refuses_a_mismatched_sqlalchemy_path(tmp_path):
    live = tmp_path / "live.db"
    staged = tmp_path / "staged.db"
    initialize(live)
    initialize(staged)
    live_before = live.read_bytes()
    staged_before = staged.read_bytes()

    result = preflight(live, staged)

    assert result.returncode != 0
    assert "not using the staged path" in result.stderr
    assert live.read_bytes() == live_before
    assert staged.read_bytes() == staged_before


def test_preflight_rejects_missing_model_column_at_current_head(tmp_path):
    database = tmp_path / "staged.db"
    initialize(database)
    connection = sqlite3.connect(database)
    try:
        connection.execute("ALTER TABLE candidates DROP COLUMN message")
        connection.commit()
    finally:
        connection.close()

    result = preflight(database, database)

    assert result.returncode != 0
    assert "missing columns" in result.stderr
    assert "message" in result.stderr


def test_preflight_rejects_missing_unique_index(tmp_path):
    database = tmp_path / "staged.db"
    initialize(database)
    connection = sqlite3.connect(database)
    try:
        connection.execute("DROP INDEX ix_candidates_dedupe_key")
        connection.commit()
    finally:
        connection.close()

    result = preflight(database, database)

    assert result.returncode != 0
    assert "ix_candidates_dedupe_key" in result.stderr
