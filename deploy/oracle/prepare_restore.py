#!/usr/bin/env python3
"""Migrate and validate a staged SQLite copy inside the application container.

This file is bind-mounted only into the restore script's short-lived container.
It deliberately refuses the live database filename and verifies SQLAlchemy's
actual path before running any migration.
"""

from __future__ import annotations

import sys
from pathlib import Path

from alembic.config import Config as AlembicConfig
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from flask import current_app
from flask_migrate import upgrade
from sqlalchemy import inspect

from school_hiring import create_app
from school_hiring.extensions import db
from school_hiring.services.school import get_settings


def validate_schema() -> None:
    """Require the current models' tables, columns, and explicit indexes."""
    inspector = inspect(db.engine)
    problems: list[str] = []
    for table in db.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            problems.append(f"missing table {table.name}")
            continue
        actual_columns = {
            column["name"] for column in inspector.get_columns(table.name)
        }
        expected_columns = set(table.columns.keys())
        missing_columns = sorted(expected_columns - actual_columns)
        if missing_columns:
            problems.append(f"{table.name} missing columns: {', '.join(missing_columns)}")

        actual_indexes = {
            index["name"]: index for index in inspector.get_indexes(table.name)
        }
        for index in table.indexes:
            actual = actual_indexes.get(index.name)
            expected_columns_in_order = list(index.columns.keys())
            if (
                actual is None
                or list(actual.get("column_names") or []) != expected_columns_in_order
                or bool(actual.get("unique")) != bool(index.unique)
            ):
                problems.append(f"missing or different index {index.name}")
    if problems:
        raise RuntimeError("Staged schema validation failed: " + "; ".join(problems))


def validate_migration_head() -> None:
    config = AlembicConfig()
    config.set_main_option("script_location", current_app.config["MIGRATIONS_DIR"])
    script = ScriptDirectory.from_config(config)
    expected = set(script.get_heads())
    with db.engine.connect() as connection:
        actual = set(MigrationContext.configure(connection).get_current_heads())
    if actual != expected:
        raise RuntimeError(
            f"Staged migration head mismatch: expected {sorted(expected)}, got {sorted(actual)}"
        )


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: prepare_restore.py STAGED_DATABASE_PATH", file=sys.stderr)
        return 2
    expected_path = Path(sys.argv[1]).resolve()
    if expected_path.name == "school_hiring.db":
        print("Refusing to migrate the live database filename during restore preflight", file=sys.stderr)
        return 2

    app = create_app()
    with app.app_context():
        if db.engine.url.get_backend_name() != "sqlite" or not db.engine.url.database:
            print("Restore preflight requires an explicit SQLite database", file=sys.stderr)
            return 2
        actual_path = Path(db.engine.url.database).resolve()
        if actual_path != expected_path:
            print("Refusing preflight: SQLAlchemy is not using the staged path", file=sys.stderr)
            return 2

        # Only this verified staged copy is migrated. The live target remains
        # untouched until a separate atomic replacement after these checks.
        upgrade(directory=app.config["MIGRATIONS_DIR"])
        get_settings()
        validate_schema()
        validate_migration_head()
    print("Staged restore preflight passed; live database has not been replaced.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Staged restore preflight failed: {error}", file=sys.stderr)
        raise SystemExit(2) from error
