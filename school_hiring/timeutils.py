"""Timezone conversion for demo scheduling in the school's local time."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from flask import current_app


def school_timezone() -> ZoneInfo:
    return ZoneInfo(current_app.config["SCHOOL_TIMEZONE"])


def local_to_utc(value: datetime) -> datetime:
    """Interpret a datetime-local form value as school local time."""

    if value.tzinfo is None:
        value = value.replace(tzinfo=school_timezone())
    return value.astimezone(UTC)


def to_school_time(value: datetime) -> datetime:
    """Convert database values, including naive SQLite values, for display."""

    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(school_timezone())
