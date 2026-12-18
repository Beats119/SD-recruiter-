from __future__ import annotations

import sqlite3

from sqlalchemy import select

from school_hiring.extensions import db
from school_hiring.models import StaffUser, Vacancy


def test_create_admin_prompts_and_hashes_password(app):
    runner = app.test_cli_runner()
    result = runner.invoke(
        args=["create-admin", "--name", "New Staff", "--email", "new@example.com"],
        input="long-password-123\nlong-password-123\n",
    )

    assert result.exit_code == 0, result.output
    user = db.session.scalar(select(StaffUser).where(StaffUser.email == "new@example.com"))
    assert user is not None
    assert user.check_password("long-password-123")
    assert user.password_hash != "long-password-123"
    assert "long-password-123" not in result.output


def test_create_admin_rejects_duplicate_email(app):
    runner = app.test_cli_runner()
    result = runner.invoke(
        args=["create-admin", "--name", "Duplicate", "--email", "head@example.com"],
        input="long-password-123\nlong-password-123\n",
    )
    assert result.exit_code != 0
    assert "already exists" in result.output


def test_init_db_does_not_add_demo_vacancies(app):
    result = app.test_cli_runner().invoke(args=["init-db"])
    assert result.exit_code == 0, result.output
    assert db.session.scalar(select(Vacancy)) is None
    assert "No demo vacancies" in result.output


def test_sqlite_backup_contains_register_data(app, tmp_path, vacancy_factory):
    vacancy_factory(subject="Mathematics")
    output = tmp_path / "backups" / "school-backup.db"

    result = app.test_cli_runner().invoke(
        args=["backup-db", "--output", str(output)]
    )

    assert result.exit_code == 0, result.output
    assert output.exists()
    connection = sqlite3.connect(output)
    try:
        subject = connection.execute("SELECT subject FROM vacancies").fetchone()[0]
        staff_count = connection.execute("SELECT COUNT(*) FROM staff_users").fetchone()[0]
    finally:
        connection.close()
    assert subject == "Mathematics"
    assert staff_count == 1


def test_backup_refuses_to_overwrite_existing_file(app, tmp_path):
    output = tmp_path / "existing.db"
    output.write_bytes(b"do not overwrite")
    result = app.test_cli_runner().invoke(
        args=["backup-db", "--output", str(output)]
    )
    assert result.exit_code != 0
    assert output.read_bytes() == b"do not overwrite"
