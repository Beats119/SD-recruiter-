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
from ..models import DEMO_MODES, Candidate, Demo, Notification, utc_now
from ..timeutils import to_school_time
from .school import get_settings

# Notification kinds stored in payload so staff history can tell a school
# alert from an applicant-facing email without a schema change.
KIND_SCHOOL_ALERT = "school_alert"
KIND_APPLICATION_ACK = "application_ack"
KIND_DEMO_INVITE = "demo_invite"

KIND_LABELS = {
    KIND_SCHOOL_ALERT: "School alert",
    KIND_APPLICATION_ACK: "Applicant acknowledgement",
    KIND_DEMO_INVITE: "Demo / interview invite",
}


def notification_kind(notification: Notification) -> str:
    return (notification.payload or {}).get("kind", KIND_SCHOOL_ALERT)


def enqueue_notification(
    *,
    candidate: Candidate,
    channel: str,
    recipient: str,
    subject: str = "",
    body: str,
    payload: dict | None = None,
    idempotency_key: str | None = None,
) -> Notification:
    """Add one idempotent outbox row without committing the transaction."""

    if idempotency_key is None:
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


def _position(candidate: Candidate) -> str:
    vacancy = candidate.vacancy
    if vacancy is None:
        return "Teacher"
    return f"{vacancy.subject} Teacher — {vacancy.classes}"


def _contact_lines(settings) -> tuple[str, str]:
    """English and Hindi contact guidance from school settings."""

    contacts = []
    if settings.contact_email:
        contacts.append(f"email {settings.contact_email}")
    if settings.whatsapp_number:
        contacts.append(f"WhatsApp +{settings.whatsapp_number}")
    if not contacts:
        return (
            "Please keep your phone reachable; the school will contact you.",
            "कृपया अपना फोन उपलब्ध रखें; विद्यालय आपसे संपर्क करेगा।",
        )
    joined = " or ".join(contacts)
    return (
        f"If you need to reach the school, please {joined}.",
        f"विद्यालय से संपर्क करने के लिए कृपया {joined} पर संपर्क करें।",
    )


def queue_applicant_acknowledgement(
    candidate: Candidate, settings
) -> Notification | None:
    """Queue the bilingual application-received email to the applicant."""

    if not candidate.email:
        return None
    position = _position(candidate)
    contact_en, contact_hi = _contact_lines(settings)
    reply_note = (
        "You may reply to this email to reach the school."
        if settings.contact_email
        else "No reply is needed to this email."
    )
    body = (
        f"Dear {candidate.name},\n\n"
        f"Thank you for applying to {settings.school_name} "
        f"({settings.location}).\n"
        f"We have received your application for {position}.\n"
        f"Your application reference is {candidate.reference}. "
        "Please keep it for any future communication.\n\n"
        "What happens next: the school will review applications and contact "
        "shortlisted teachers for a demo class and interview in person. "
        f"{reply_note}\n"
        f"{contact_en}\n\n"
        "Privacy: your details are kept in the school's private hiring "
        "register, used only for recruitment, and are not shown publicly.\n\n"
        "—\n\n"
        f"प्रिय {candidate.name},\n\n"
        f"{settings.school_name} ({settings.location}) में आवेदन करने के लिए "
        "धन्यवाद।\n"
        f"हमें {position} के लिए आपका आवेदन प्राप्त हो गया है।\n"
        f"आपका आवेदन संदर्भ क्रमांक {candidate.reference} है। "
        "कृपया इसे भविष्य के संपर्क के लिए संभालकर रखें।\n\n"
        "आगे क्या होगा: विद्यालय आवेदनों की समीक्षा करेगा और चयनित "
        "शिक्षकों से डेमो कक्षा व साक्षात्कार के लिए संपर्क करेगा।\n"
        f"{contact_hi}\n\n"
        "गोपनीयता: आपकी जानकारी विद्यालय के निजी भर्ती रजिस्टर में रखी "
        "जाती है, केवल भर्ती के लिए उपयोग होती है और सार्वजनिक रूप से "
        "नहीं दिखाई जाती।\n\n"
        f"— {settings.school_name}"
    )
    payload: dict = {"kind": KIND_APPLICATION_ACK}
    if settings.contact_email:
        payload["reply_to"] = settings.contact_email
    return enqueue_notification(
        candidate=candidate,
        channel="email",
        recipient=candidate.email,
        subject=(
            f"Application received {candidate.reference}: "
            f"{position} at {settings.school_name}"
        ),
        body=body,
        payload=payload,
        idempotency_key=f"application:{candidate.public_id}:applicant-ack-email",
    )


def queue_demo_invite(candidate: Candidate, demo: Demo) -> Notification | None:
    """Queue the bilingual demo/interview invite email to the applicant.

    The idempotency key includes the demo time and mode, so re-queueing the
    same schedule is a no-op while a reschedule produces a fresh invite.
    """

    if not candidate.email:
        return None
    settings = get_settings(commit=False)
    position = _position(candidate)
    local_time = to_school_time(demo.scheduled_for)
    when = local_time.strftime("%d %b %Y at %I:%M %p")
    mode_label = DEMO_MODES.get(demo.mode, demo.mode)
    if demo.mode == "in_person":
        venue_en = f"{settings.school_name}, {settings.location}"
        venue_hi = f"{settings.school_name}, {settings.location}"
    elif demo.mode == "phone":
        venue_en = f"By phone — the school will call you on +{candidate.phone}"
        venue_hi = f"फोन द्वारा — विद्यालय आपको +{candidate.phone} पर कॉल करेगा"
    else:
        venue_en = "Online (joining details below, if provided)"
        venue_hi = "ऑनलाइन (जुड़ने का विवरण नीचे, यदि दिया गया हो)"
    details_en = f"\nDetails: {demo.details}" if demo.details else ""
    details_hi = f"\nविवरण: {demo.details}" if demo.details else ""
    contact_en, contact_hi = _contact_lines(settings)

    previous = db.session.scalars(
        select(Notification).where(
            Notification.candidate_id == candidate.id,
            Notification.channel == "email",
        )
    ).all()
    rescheduled = any(
        notification_kind(item) == KIND_DEMO_INVITE for item in previous
    )
    subject_prefix = "Updated demo invite" if rescheduled else "Demo invite"
    updated_en = (
        "This replaces any earlier demo invitation.\n" if rescheduled else ""
    )
    updated_hi = (
        "यह पहले के डेमो निमंत्रण का स्थान लेता है।\n" if rescheduled else ""
    )
    body = (
        f"Dear {candidate.name},\n\n"
        f"You are invited to a demo class and interview at "
        f"{settings.school_name} for {position}.\n"
        f"{updated_en}"
        f"Date and time: {when}\n"
        f"Mode: {mode_label}\n"
        f"Venue: {venue_en}{details_en}\n"
        f"Application reference: {candidate.reference}\n\n"
        "Please arrive a little early and bring your original certificates "
        "and one photo ID.\n"
        f"{contact_en}\n\n"
        "—\n\n"
        f"प्रिय {candidate.name},\n\n"
        f"आपको {settings.school_name} में {position} के लिए डेमो कक्षा व "
        "साक्षात्कार हेतु आमंत्रित किया जाता है।\n"
        f"{updated_hi}"
        f"तिथि व समय: {when}\n"
        f"माध्यम: {mode_label}\n"
        f"स्थान: {venue_hi}{details_hi}\n"
        f"आवेदन संदर्भ क्रमांक: {candidate.reference}\n\n"
        "कृपया थोड़ा पहले पहुँचें और अपने मूल प्रमाणपत्र व एक फोटो पहचान "
        "पत्र साथ लाएँ।\n"
        f"{contact_hi}\n\n"
        f"— {settings.school_name}"
    )
    payload: dict = {"kind": KIND_DEMO_INVITE, "demo_id": demo.id}
    if settings.contact_email:
        payload["reply_to"] = settings.contact_email
    return enqueue_notification(
        candidate=candidate,
        channel="email",
        recipient=candidate.email,
        subject=(
            f"{subject_prefix} {candidate.reference}: {position} "
            f"on {local_time.strftime('%d %b %Y')}"
        ),
        body=body,
        payload=payload,
        idempotency_key=(
            f"demo:{demo.id}:applicant-invite-email:"
            f"{demo.scheduled_for.isoformat()}:{demo.mode}"
        ),
    )


def queue_application_notifications(candidate: Candidate) -> list[Notification]:
    """Queue school alerts and the applicant acknowledgement atomically."""

    # Never commit a half-built application while creating default settings.
    settings = get_settings(commit=False)
    notifications: list[Notification] = []

    acknowledgement = queue_applicant_acknowledgement(candidate, settings)
    if acknowledgement is not None:
        notifications.append(acknowledgement)

    if not settings.notification_email and not settings.notification_whatsapp_number:
        return notifications

    vacancy = candidate.vacancy
    position = _position(candidate)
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

    if settings.notification_email:
        notifications.append(
            enqueue_notification(
                candidate=candidate,
                channel="email",
                recipient=settings.notification_email,
                subject=f"New application {candidate.reference}: {vacancy.subject} Teacher",
                body=body,
                payload={"kind": KIND_SCHOOL_ALERT},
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
                    "kind": KIND_SCHOOL_ALERT,
                    "template_parameters": [
                        candidate.name,
                        position,
                        candidate.reference,
                        review_url,
                    ],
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
