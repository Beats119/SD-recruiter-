"""Database models for the school's hiring register."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from flask_login import UserMixin
from sqlalchemy.orm import validates
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db

VACANCY_STATUSES = {
    "open": "Open",
    "filled": "Filled",
    "closed": "Closed",
}

CANDIDATE_STAGES = {
    "new": "New",
    "under_review": "Under review",
    "demo_invited": "Demo invited",
    "demo_completed": "Demo completed",
    "selected": "Selected",
    "not_selected": "Not selected",
}

CANDIDATE_SOURCES = {
    "website": "School website",
    "whatsapp": "WhatsApp",
    "referral": "Teacher / parent referral",
    "institute": "College or training institute",
    "walk_in": "Walk-in",
    "facebook": "Facebook or community group",
    "other": "Other",
}

DEMO_MODES = {
    "in_person": "At school",
    "phone": "Phone",
    "online": "Online",
}

DEMO_OUTCOMES = {
    "completed": "Demo completed — decision pending",
    "selected": "Selected",
    "not_selected": "Not selected",
    "no_show": "Did not attend",
    "cancelled": "Cancelled",
}


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_public_id() -> str:
    return str(uuid.uuid4())


class StaffUser(UserMixin, db.Model):
    """A person allowed to access private hiring information."""

    __tablename__ = "staff_users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def is_active(self) -> bool:
        return self.active


class SchoolSettings(db.Model):
    """Public school identity and contact details (one row)."""

    __tablename__ = "school_settings"

    id = db.Column(db.Integer, primary_key=True, default=1)
    school_name = db.Column(db.String(160), nullable=False, default="SD Public School")
    location = db.Column(
        db.String(255), nullable=False, default="Nakahara, Mirzapur, Uttar Pradesh"
    )
    whatsapp_number = db.Column(db.String(32), nullable=False, default="")
    contact_email = db.Column(db.String(255), nullable=False, default="")
    notification_email = db.Column(db.String(255), nullable=False, default="")
    notification_whatsapp_number = db.Column(db.String(32), nullable=False, default="")
    about = db.Column(db.Text, nullable=False, default="")
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    @validates("notification_whatsapp_number")
    def normalize_notification_whatsapp(self, _key: str, value: str) -> str:
        # Local import avoids a model <-> messaging service import cycle.
        from .services.whatsapp import normalize_phone

        return normalize_phone(value, allow_blank=True)


class Vacancy(db.Model):
    """A teaching position that can be shared with prospective teachers."""

    __tablename__ = "vacancies"

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(
        db.String(36), nullable=False, unique=True, index=True, default=new_public_id
    )
    subject = db.Column(db.String(160), nullable=False)
    classes = db.Column(db.String(160), nullable=False)
    positions = db.Column(db.Integer, nullable=False, default=1)
    qualification = db.Column(db.String(255), nullable=False, default="")
    experience = db.Column(db.String(255), nullable=False, default="")
    salary_range = db.Column(db.String(160), nullable=False, default="")
    description = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(24), nullable=False, default="open", index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    candidates = db.relationship("Candidate", back_populates="vacancy", lazy="selectin")

    @property
    def is_open(self) -> bool:
        return self.status == "open"


class Candidate(db.Model):
    """A teacher's application, whether submitted online or added by staff."""

    __tablename__ = "candidates"

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(
        db.String(36), nullable=False, unique=True, index=True, default=new_public_id
    )
    dedupe_key = db.Column(db.String(64), nullable=True, unique=True, index=True)
    vacancy_id = db.Column(db.Integer, db.ForeignKey("vacancies.id"), nullable=True)
    name = db.Column(db.String(160), nullable=False)
    phone = db.Column(db.String(32), nullable=False)
    email = db.Column(db.String(255), nullable=False, default="")
    qualification = db.Column(db.String(255), nullable=False, default="")
    experience = db.Column(db.String(255), nullable=False, default="")
    source = db.Column(db.String(32), nullable=False, default="whatsapp")
    stage = db.Column(db.String(32), nullable=False, default="new", index=True)
    contact_consent = db.Column(db.Boolean, nullable=False, default=True)
    message = db.Column(db.Text, nullable=False, default="")
    notes = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    vacancy = db.relationship("Vacancy", back_populates="candidates")

    @property
    def reference(self) -> str:
        return f"SDP-{self.public_id[:8].upper()}"

    demos = db.relationship(
        "Demo",
        back_populates="candidate",
        cascade="all, delete-orphan",
        order_by="Demo.scheduled_for.desc()",
        lazy="selectin",
    )
    notifications = db.relationship(
        "Notification",
        back_populates="candidate",
        cascade="all, delete-orphan",
        order_by="Notification.created_at.desc()",
        lazy="selectin",
    )


class Demo(db.Model):
    """A scheduled teaching demonstration and its eventual outcome."""

    __tablename__ = "demos"

    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(
        db.Integer, db.ForeignKey("candidates.id"), nullable=False, index=True
    )
    scheduled_for = db.Column(db.DateTime(timezone=True), nullable=False)
    mode = db.Column(db.String(32), nullable=False, default="in_person")
    details = db.Column(db.String(255), nullable=False, default="")
    status = db.Column(db.String(32), nullable=False, default="scheduled")
    outcome = db.Column(db.String(32), nullable=True)
    feedback = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    candidate = db.relationship("Candidate", back_populates="demos")


class Notification(db.Model):
    """A transactional outbox message for email or WhatsApp delivery."""

    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(
        db.Integer, db.ForeignKey("candidates.id"), nullable=False, index=True
    )
    channel = db.Column(db.String(24), nullable=False, index=True)
    recipient = db.Column(db.String(255), nullable=False)
    subject = db.Column(db.String(255), nullable=False, default="")
    body = db.Column(db.Text, nullable=False, default="")
    payload = db.Column(db.JSON, nullable=False, default=dict)
    status = db.Column(db.String(24), nullable=False, default="pending", index=True)
    idempotency_key = db.Column(
        db.String(160), nullable=False, unique=True, index=True
    )
    attempts = db.Column(db.Integer, nullable=False, default=0)
    last_error = db.Column(db.Text, nullable=False, default="")
    provider_message_id = db.Column(db.String(255), nullable=False, default="")
    next_attempt_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    sent_at = db.Column(db.DateTime(timezone=True), nullable=True)

    candidate = db.relationship("Candidate", back_populates="notifications")
