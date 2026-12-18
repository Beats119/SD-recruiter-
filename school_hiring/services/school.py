"""School settings access."""

from __future__ import annotations

from flask import current_app

from ..extensions import db
from ..models import SchoolSettings
from .whatsapp import normalize_phone


def get_settings() -> SchoolSettings:
    settings = db.session.get(SchoolSettings, 1)
    if settings is not None:
        return settings

    try:
        whatsapp_number = normalize_phone(
            current_app.config.get("SCHOOL_WHATSAPP_NUMBER", ""), allow_blank=True
        )
    except ValueError:
        whatsapp_number = ""

    settings = SchoolSettings(
        id=1,
        school_name="SD Public School",
        location="Nakahara, Mirzapur, Uttar Pradesh",
        whatsapp_number=whatsapp_number,
        about=(
            "SD Public School welcomes qualified and caring teachers who want to "
            "help students learn and grow in Nakahara, Mirzapur."
        ),
    )
    db.session.add(settings)
    db.session.commit()
    return settings
