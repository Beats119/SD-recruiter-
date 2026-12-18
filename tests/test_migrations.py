from __future__ import annotations

import hashlib
from pathlib import Path

import flask_migrate
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from school_hiring import create_app
from school_hiring.extensions import db
from school_hiring.services.school import get_settings

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
LEGACY_BASELINE = "0001_legacy_baseline"


def migration_app(tmp_path, database_name="migrated.db"):
    return create_app(
        {
            "TESTING": True,
            "APP_ENV": "testing",
            "SECRET_KEY": "migration-test-secret",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / database_name}",
            "WTF_CSRF_ENABLED": False,
            "RATELIMIT_ENABLED": False,
            "AUTO_CREATE_DB": False,
        }
    )


def seed_legacy_settings(connection):
    connection.execute(
        text(
            "INSERT INTO school_settings "
            "(id, school_name, location, whatsapp_number, contact_email, about, updated_at) "
            "VALUES (1, :name, :location, '', '', 'Legacy introduction', :updated_at)"
        ),
        {
            "name": "SD Public School",
            "location": "Nakahara, Mirzapur",
            "updated_at": "2026-01-01 00:00:00",
        },
    )


def seed_legacy_vacancy(connection):
    connection.execute(
        text(
            "INSERT INTO vacancies "
            "(public_id, subject, classes, positions, qualification, experience, "
            "salary_range, description, status, created_at, updated_at) VALUES "
            "('legacy-vacancy', 'Mathematics', 'Classes 6–8', 1, 'B.Ed.', '', "
            "'', 'Legacy vacancy', 'open', :timestamp, :timestamp)"
        ),
        {"timestamp": "2026-01-01 00:00:00"},
    )
    return connection.execute(
        text("SELECT id FROM vacancies WHERE public_id = 'legacy-vacancy'")
    ).scalar_one()


def seed_legacy_candidate(
    connection, vacancy_id, public_id, *, name, phone, source="website"
):
    connection.execute(
        text(
            "INSERT INTO candidates "
            "(public_id, vacancy_id, name, phone, email, qualification, experience, "
            "source, stage, contact_consent, notes, created_at, updated_at) VALUES "
            "(:public_id, :vacancy_id, :name, :phone, '', 'B.Ed.', '', "
            ":source, 'new', true, '', :timestamp, :timestamp)"
        ),
        {
            "public_id": public_id,
            "vacancy_id": vacancy_id,
            "name": name,
            "phone": phone,
            "source": source,
            "timestamp": "2026-01-01 00:00:00",
        },
    )


def assert_schema_matches_models():
    with db.engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), db.metadata)
    assert differences == []


def test_initial_migration_creates_current_schema_on_fresh_database(tmp_path):
    app = migration_app(tmp_path)

    with app.app_context():
        flask_migrate.upgrade(directory=str(MIGRATIONS_DIR))
        inspector = inspect(db.engine)
        tables = set(inspector.get_table_names())
        assert {
            "alembic_version",
            "staff_users",
            "school_settings",
            "vacancies",
            "candidates",
            "demos",
            "notifications",
        } <= tables

        candidate_columns = {
            column["name"] for column in inspector.get_columns("candidates")
        }
        assert {"message", "dedupe_key", "public_id"} <= candidate_columns
        settings_columns = {
            column["name"] for column in inspector.get_columns("school_settings")
        }
        assert {"notification_email", "notification_whatsapp_number"} <= settings_columns
        assert_schema_matches_models()

        settings = get_settings()
        assert settings.notification_email == ""
        assert settings.notification_whatsapp_number == ""


def test_init_db_command_runs_migrations_when_auto_create_is_disabled(tmp_path):
    app = migration_app(tmp_path, "command.db")

    with app.app_context():
        result = app.test_cli_runner().invoke(args=["init-db"])
        assert result.exit_code == 0, result.output
        assert "alembic_version" in inspect(db.engine).get_table_names()
        assert get_settings().school_name == "SD Public School"


def test_legacy_database_upgrades_and_backfills_only_website_dedupe_keys(tmp_path):
    app = migration_app(tmp_path, "legacy.db")

    with app.app_context():
        flask_migrate.upgrade(directory=str(MIGRATIONS_DIR), revision=LEGACY_BASELINE)
        legacy_columns = {
            column["name"] for column in inspect(db.engine).get_columns("candidates")
        }
        assert "message" not in legacy_columns
        assert "dedupe_key" not in legacy_columns

        with db.engine.begin() as connection:
            seed_legacy_settings(connection)
            vacancy_id = seed_legacy_vacancy(connection)
            seed_legacy_candidate(
                connection,
                vacancy_id,
                "11111111-1111-1111-1111-111111111111",
                name="  Seema   Singh ",
                phone="0091 98123 45678",
            )
            seed_legacy_candidate(
                connection,
                vacancy_id,
                "22222222-2222-2222-2222-222222222222",
                name="Seema Singh",
                phone="919812345678",
                source="whatsapp",
            )

        flask_migrate.upgrade(directory=str(MIGRATIONS_DIR))
        assert_schema_matches_models()

        rows = db.session.execute(
            text(
                "SELECT public_id, dedupe_key, message FROM candidates ORDER BY public_id"
            )
        ).mappings().all()
        expected = hashlib.sha256(
            f"{vacancy_id}:seema singh:919812345678".encode()
        ).hexdigest()
        assert rows[0]["dedupe_key"] == expected
        assert rows[0]["message"] == ""
        assert rows[1]["dedupe_key"] is None
        settings = db.session.execute(
            text(
                "SELECT school_name, about, notification_email, "
                "notification_whatsapp_number FROM school_settings WHERE id = 1"
            )
        ).mappings().one()
        assert settings == {
            "school_name": "SD Public School",
            "about": "Legacy introduction",
            "notification_email": "",
            "notification_whatsapp_number": "",
        }


def test_legacy_duplicate_keys_stop_before_schema_changes_or_data_loss(tmp_path):
    app = migration_app(tmp_path, "legacy-duplicates.db")

    with app.app_context():
        flask_migrate.upgrade(directory=str(MIGRATIONS_DIR), revision=LEGACY_BASELINE)
        with db.engine.begin() as connection:
            vacancy_id = seed_legacy_vacancy(connection)
            seed_legacy_candidate(
                connection,
                vacancy_id,
                "11111111-1111-1111-1111-111111111111",
                name="Seema Singh",
                phone="919812345678",
            )
            seed_legacy_candidate(
                connection,
                vacancy_id,
                "22222222-2222-2222-2222-222222222222",
                name="  SEEMA   singh ",
                phone="0091 98123 45678",
            )

        with pytest.raises(ValueError, match="duplicate"):
            flask_migrate.upgrade(directory=str(MIGRATIONS_DIR))

        inspector = inspect(db.engine)
        columns = {column["name"] for column in inspector.get_columns("candidates")}
        assert "dedupe_key" not in columns
        assert db.session.execute(text("SELECT COUNT(*) FROM candidates")).scalar_one() == 2
        version = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == LEGACY_BASELINE
