"""Local setup, staff-account, and backup commands."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import click
from email_validator import EmailNotValidError, validate_email
from flask import current_app
from flask.cli import with_appcontext

from .extensions import db
from .models import StaffUser
from .services.school import get_settings


def register_commands(app) -> None:
    @app.cli.command("init-db")
    @with_appcontext
    def init_db() -> None:
        """Create missing tables and the default school settings row."""

        db.create_all()
        get_settings()
        click.echo("Database initialized. No demo vacancies or teacher data were added.")

    @app.cli.command("create-admin")
    @click.option("--name", prompt="Staff name")
    @click.option("--email", prompt="Login email")
    @with_appcontext
    def create_admin(name: str, email: str) -> None:
        """Create a staff login; the password is prompted without echoing."""

        db.create_all()
        name = name.strip()
        if not name:
            raise click.ClickException("Staff name cannot be blank.")
        try:
            email = validate_email(email, check_deliverability=False).normalized.lower()
        except EmailNotValidError as exc:
            raise click.ClickException(f"Invalid email: {exc}") from exc
        if db.session.query(StaffUser).filter_by(email=email).first():
            raise click.ClickException("A staff account with that email already exists.")

        password = click.prompt(
            "Choose a password (at least 12 characters)",
            hide_input=True,
            confirmation_prompt=True,
        )
        if not 12 <= len(password) <= 256:
            raise click.ClickException("Password must be between 12 and 256 characters.")

        user = StaffUser(name=name, email=email, active=True)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Staff account created for {email}. The password was not saved in plain text.")

    @app.cli.command("backup-db")
    @click.option(
        "--output",
        required=True,
        type=click.Path(path_type=Path),
        help="New SQLite backup file path.",
    )
    @with_appcontext
    def backup_db(output: Path) -> None:
        """Create a consistent online backup of a SQLite database."""

        url = db.engine.url
        if url.get_backend_name() != "sqlite":
            raise click.ClickException(
                "This command supports SQLite. For PostgreSQL, use pg_dump with your provider."
            )
        database = url.database
        if not database or database == ":memory:":
            raise click.ClickException("The SQLite database path could not be determined.")
        source_path = Path(database)
        if not source_path.is_absolute():
            source_path = Path(current_app.instance_path) / source_path
        if output.exists():
            raise click.ClickException("Output file already exists; choose a new path.")
        output.parent.mkdir(parents=True, exist_ok=True)

        source = sqlite3.connect(source_path)
        try:
            destination = sqlite3.connect(output)
            try:
                source.backup(destination)
            finally:
                destination.close()
        finally:
            source.close()
        click.echo(f"Backup created at {output}")
