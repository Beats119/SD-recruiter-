"""Transactional outbox for application notifications.

Enqueue functions never commit; the surrounding application workflow owns the
transaction. Delivery adapters and retries are added independently of submission.
"""

from __future__ import annotations

from datetime import timedelta

from flask import current_app, url_for
from sqlalchemy import select

from ..extensions import db
from ..integrations import NotificationDeliveryError
from ..integrations.smtp_email import SMTPEmailAdapter
from ..integrations.whatsapp_cloud import WhatsAppCloudAdapter
from ..models import Candidate, Notification, utc_now
from .school import get_settings


def enqueue_notification(
    *,
    candidate: Candidate,
    channel: str,
    recipient: str,
    subject: str = "",
    body: str,
    payload: dict | None = None,
) -> Notification:
    """Add one idempotent outbox row without committing the transaction."""

    idempotency_key = f"application:{candidate.public_id}:school-{channel}"
    existing = db.session.scalar(
        select(Notification).where(Notification.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing

    notification = Notification(
        candidate=candidate,
        channel=channel,
        recipient=recipient,
        subject=subject,
        body=body,
        payload=payload or {},
        status="pending",
        idempotency_key=idempotency_key,
    )
    db.session.add(notification)
    return notification


def queue_application_notifications(candidate: Candidate) -> list[Notification]:
    """Queue school alerts for a flushed, not-yet-committed application."""

    # Never commit a half-built application while creating default settings.
    settings = get_settings(commit=False)
    if not settings.notification_email and not settings.notification_whatsapp_number:
        return []

    vacancy = candidate.vacancy
    position = f"{vacancy.subject} Teacher — {vacancy.classes}"
    review_url = url_for(
        "staff.candidate_detail", candidate_id=candidate.id, _external=True
    )
    body = (
        "New SD Public School teacher application\n\n"
        f"Reference: {candidate.reference}\n"
        f"Vacancy: {position}\n"
        f"Teacher: {candidate.name}\n"
        f"Phone: +{candidate.phone}\n"
        f"Email: {candidate.email or 'Not provided'}\n"
        f"Qualification: {candidate.qualification}\n"
        f"Experience: {candidate.experience or 'Not provided'}\n"
        f"Message: {candidate.message or 'Not provided'}\n\n"
        f"Review application: {review_url}"
    )
    notifications = []

    if settings.notification_email:
        notifications.append(
            enqueue_notification(
                candidate=candidate,
                channel="email",
                recipient=settings.notification_email,
                subject=f"New application {candidate.reference}: {vacancy.subject} Teacher",
                body=body,
            )
        )

    if settings.notification_whatsapp_number:
        notifications.append(
            enqueue_notification(
                candidate=candidate,
                channel="whatsapp",
                recipient=settings.notification_whatsapp_number,
                body=body,
                payload={
                    "template_parameters": [
                        candidate.name,
                        position,
                        candidate.reference,
                        review_url,
                    ]
                },
            )
        )

    return notifications


def get_adapter(channel: str):
    """Construct the configured provider adapter for one channel."""

    if channel == "email":
        return SMTPEmailAdapter(current_app.config)
    if channel == "whatsapp":
        return WhatsAppCloudAdapter(current_app.config)
    raise NotificationDeliveryError(f"Unsupported notification channel: {channel}")


def dispatch_pending(limit: int = 20) -> dict[str, int]:
    """Deliver due outbox rows independently; intended for one worker process."""

    now = utc_now()
    notifications = db.session.scalars(
        select(Notification)
        .where(
            Notification.status == "pending",
            Notification.attempts < 5,
            Notification.next_attempt_at <= now,
        )
        .order_by(Notification.created_at.asc())
        .limit(limit)
    ).all()
    summary = {"sent": 0, "failed": 0}

    for notification in notifications:
        try:
            provider_message_id = get_adapter(notification.channel).send(notification)
        except Exception as exc:  # Keep one provider failure isolated from other rows.
            notification.attempts += 1
            notification.last_error = (str(exc) or exc.__class__.__name__)[:1000]
            notification.status = "pending" if notification.attempts < 5 else "failed"
            delay_minutes = min(2**notification.attempts, 60)
            notification.next_attempt_at = utc_now() + timedelta(minutes=delay_minutes)
            notification.updated_at = utc_now()
            db.session.commit()
            summary["failed"] += 1
        else:
            notification.attempts += 1
            notification.status = "sent"
            notification.provider_message_id = provider_message_id
            notification.last_error = ""
            notification.sent_at = utc_now()
            notification.updated_at = utc_now()
            db.session.commit()
            summary["sent"] += 1

    return summary
