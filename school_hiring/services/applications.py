"""Teacher application submission rules."""

from __future__ import annotations

import hashlib

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import Candidate, Vacancy
from .notifications import queue_application_notifications
from .whatsapp import normalize_phone


def dedupe_key_for(vacancy_id: int, name: str, phone: str) -> str:
    normalized_name = " ".join(name.split()).casefold()
    value = f"{vacancy_id}:{normalized_name}:{phone}"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def find_by_dedupe_key(dedupe_key: str) -> Candidate | None:
    return db.session.scalar(
        select(Candidate).where(Candidate.dedupe_key == dedupe_key)
    )


def submit_application(
    *,
    vacancy: Vacancy,
    name: str,
    phone: str,
    email: str = "",
    qualification: str,
    experience: str = "",
    message: str = "",
    contact_consent: bool,
) -> tuple[Candidate, bool]:
    """Create an application, or return an exact existing submission.

    The boolean result is False for a duplicate. A database unique constraint
    resolves concurrent submissions; notifications share the same transaction.
    """

    if not vacancy.is_open:
        raise ValueError("This vacancy is not accepting applications.")
    if not contact_consent:
        raise ValueError("Contact consent is required.")

    clean_name = " ".join(name.split())
    clean_phone = normalize_phone(phone)
    dedupe_key = dedupe_key_for(vacancy.id, clean_name, clean_phone)
    existing = find_by_dedupe_key(dedupe_key)
    if existing is not None:
        return existing, False
    if clean_phone.startswith("91") and len(clean_phone) == 12:
        # Records stored before phone normalization added the country code
        # carry a dedupe key built from the bare 10-digit number.
        legacy_key = dedupe_key_for(vacancy.id, clean_name, clean_phone[2:])
        existing = find_by_dedupe_key(legacy_key)
        if existing is not None:
            return existing, False

    candidate = Candidate(
        vacancy=vacancy,
        name=clean_name,
        phone=clean_phone,
        email=email.strip().lower(),
        qualification=qualification.strip(),
        experience=experience.strip(),
        message=message.strip(),
        source="website",
        stage="new",
        contact_consent=True,
        dedupe_key=dedupe_key,
    )
    db.session.add(candidate)
    try:
        db.session.flush()  # Assign ID/public ID before constructing links.
        queue_application_notifications(candidate)
        db.session.commit()
    except IntegrityError:
        # Another request may have committed the same unique key after our lookup.
        db.session.rollback()
        existing = find_by_dedupe_key(dedupe_key)
        if existing is not None:
            return existing, False
        raise
    except Exception:
        db.session.rollback()
        raise
    return candidate, True
