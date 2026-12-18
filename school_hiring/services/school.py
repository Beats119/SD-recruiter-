"""School settings access."""

from __future__ import annotations

from flask import current_app

from ..extensions import db
from ..models import SchoolSettings
from .whatsapp import normalize_phone


def get_settings(*, commit: bool = True) -> SchoolSettings:
    """Return singleton settings; atomic workflows can defer the settings commit."""

    settings = db.session.get(SchoolSettings, 1)
    if settings is not None:
        return settings

    def normalized_env(key: str) -> str:
        try:
            return normalize_phone(current_app.config.get(key, ""), allow_blank=True)
        except ValueError:
            return ""

    settings = SchoolSettings(
        id=1,
        school_name="SD Public School",
        location="Nakahara, Mirzapur, Uttar Pradesh",
        whatsapp_number=normalized_env("SCHOOL_WHATSAPP_NUMBER"),
        notification_email=current_app.config.get("SCHOOL_NOTIFICATION_EMAIL", "")
        .strip()
        .lower(),
        notification_whatsapp_number=normalized_env(
            "SCHOOL_NOTIFICATION_WHATSAPP_NUMBER"
        ),
        about=(
            "SD Public School welcomes qualified and caring teachers who want to "
            "help students learn and grow in Nakahara, Mirzapur."
        ),
    )
    db.session.add(settings)
    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return settings
