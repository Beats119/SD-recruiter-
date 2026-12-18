"""Add direct applications, deterministic dedupe keys, and notification outbox.

Revision ID: 0002_application_outbox
Revises: 0001_legacy_baseline
Create Date: 2026-12-18
"""

import hashlib
import re

import sqlalchemy as sa
from alembic import op

revision = "0002_application_outbox"
down_revision = "0001_legacy_baseline"
branch_labels = None
depends_on = None


def _normalize_legacy_phone(value):
    """Match the application normalization at this migration's version."""

    raw = (value or "").strip()
    if raw and not re.fullmatch(r"[0-9+().\-\s]+", raw):
        raise ValueError("invalid phone punctuation")
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("00"):
        digits = digits[2:]
    if not 8 <= len(digits) <= 15:
        raise ValueError("phone must contain 8–15 digits")
    if digits.startswith("0"):
        raise ValueError("phone has a leading zero instead of a country code")
    return digits


def _website_dedupe_keys():
    """Preflight all keys before DDL; never silently discard legacy duplicates."""

    rows = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT id, vacancy_id, name, phone FROM candidates "
                "WHERE source = 'website' AND vacancy_id IS NOT NULL ORDER BY id"
            )
        )
        .mappings()
        .all()
    )
    keys = {}
    first_candidate_for_key = {}
    duplicates = []
    for row in rows:
        candidate_id = row["id"]
        try:
            phone = _normalize_legacy_phone(row["phone"])
        except ValueError as exc:
            raise ValueError(
                f"Cannot backfill legacy website candidate {candidate_id}: {exc}"
            ) from exc
        normalized_name = " ".join(row["name"].split()).casefold()
        value = f"{row['vacancy_id']}:{normalized_name}:{phone}"
        key = hashlib.sha256(value.encode("utf-8")).hexdigest()
        if key in first_candidate_for_key:
            duplicates.append((first_candidate_for_key[key], candidate_id))
        else:
            first_candidate_for_key[key] = candidate_id
        keys[candidate_id] = key

    if duplicates:
        pairs = ", ".join(f"{first}/{second}" for first, second in duplicates)
        raise ValueError(
            "Legacy duplicate application dedupe keys require manual review; "
            f"candidate ID pairs: {pairs}. No schema changes were applied."
        )
    return keys


def upgrade():
    # This query and collision check deliberately happen before any schema DDL.
    dedupe_keys = _website_dedupe_keys()

    with op.batch_alter_table("school_settings", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "notification_email",
                sa.String(length=255),
                nullable=False,
                server_default="",
            )
        )
        batch_op.add_column(
            sa.Column(
                "notification_whatsapp_number",
                sa.String(length=32),
                nullable=False,
                server_default="",
            )
        )
    with op.batch_alter_table("school_settings", schema=None) as batch_op:
        batch_op.alter_column("notification_email", server_default=None)
        batch_op.alter_column(
            "notification_whatsapp_number", server_default=None
        )

    with op.batch_alter_table("candidates", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("message", sa.Text(), nullable=False, server_default="")
        )
        batch_op.add_column(sa.Column("dedupe_key", sa.String(length=64), nullable=True))
    with op.batch_alter_table("candidates", schema=None) as batch_op:
        batch_op.alter_column("message", server_default=None)

    if dedupe_keys:
        op.get_bind().execute(
            sa.text("UPDATE candidates SET dedupe_key = :key WHERE id = :id"),
            [{"id": candidate_id, "key": key} for candidate_id, key in dedupe_keys.items()],
        )
    with op.batch_alter_table("candidates", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_candidates_dedupe_key"), ["dedupe_key"], unique=True
        )

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("candidate_id", sa.Integer(), nullable=False),
        sa.Column("channel", sa.String(length=24), nullable=False),
        sa.Column("recipient", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=False),
        sa.Column("provider_message_id", sa.String(length=255), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("notifications", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_notifications_candidate_id"), ["candidate_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_notifications_channel"), ["channel"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_notifications_idempotency_key"),
            ["idempotency_key"],
            unique=True,
        )
        batch_op.create_index(
            batch_op.f("ix_notifications_next_attempt_at"),
            ["next_attempt_at"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_notifications_status"), ["status"], unique=False
        )


def downgrade():
    with op.batch_alter_table("notifications", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_notifications_status"))
        batch_op.drop_index(batch_op.f("ix_notifications_next_attempt_at"))
        batch_op.drop_index(batch_op.f("ix_notifications_idempotency_key"))
        batch_op.drop_index(batch_op.f("ix_notifications_channel"))
        batch_op.drop_index(batch_op.f("ix_notifications_candidate_id"))
    op.drop_table("notifications")

    with op.batch_alter_table("candidates", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_candidates_dedupe_key"))
    with op.batch_alter_table("candidates", schema=None) as batch_op:
        batch_op.drop_column("dedupe_key")
        batch_op.drop_column("message")

    with op.batch_alter_table("school_settings", schema=None) as batch_op:
        batch_op.drop_column("notification_whatsapp_number")
        batch_op.drop_column("notification_email")
