from __future__ import annotations

import pytest
from sqlalchemy import select

import school_hiring.models as models
from school_hiring.extensions import db
from school_hiring.models import Candidate
from school_hiring.services.school import get_settings


def application_data(**overrides):
    data = {
        "name": "Seema Singh",
        "phone": "+91 98123 45678",
        "email": "seema@example.com",
        "qualification": "B.Ed. Mathematics",
        "experience": "3 years",
        "message": "Available on weekday mornings.",
        "contact_consent": "y",
        "website": "",
    }
    data.update(overrides)
    return data


def configure_school_recipients():
    settings = get_settings()
    settings.notification_email = "recruitment@example.com"
    settings.notification_whatsapp_number = "+91 99999 11111"
    db.session.commit()
    db.session.expire_all()
    return get_settings()


def test_application_queues_school_email_and_whatsapp_atomically(client, vacancy_factory):
    vacancy = vacancy_factory(subject="Mathematics")
    settings = configure_school_recipients()
    assert settings.notification_email == "recruitment@example.com"
    assert settings.notification_whatsapp_number == "919999911111"

    response = client.post(
        f"/v/{vacancy.public_id}/apply", data=application_data()
    )

    assert response.status_code == 302
    candidate = db.session.scalar(select(Candidate))
    notifications = db.session.scalars(
        select(models.Notification).order_by(models.Notification.channel)
    ).all()
    assert candidate is not None
    # Two school alerts plus the applicant acknowledgement email.
    assert len(notifications) == 3

    email = next(
        item
        for item in notifications
        if item.channel == "email" and item.recipient == "recruitment@example.com"
    )
    whatsapp = next(item for item in notifications if item.channel == "whatsapp")
    assert email.recipient == "recruitment@example.com"
    assert email.status == "pending"
    assert candidate.reference in email.subject
    assert "Mathematics Teacher" in email.subject
    assert "Seema Singh" in email.body
    assert "919812345678" in email.body
    assert "B.Ed. Mathematics" in email.body
    assert f"/staff/candidates/{candidate.id}" in email.body

    assert whatsapp.recipient == "919999911111"
    assert whatsapp.status == "pending"
    assert whatsapp.payload["template_parameters"] == [
        "Seema Singh",
        "Mathematics Teacher — Classes 6–8",
        candidate.reference,
        f"http://localhost/staff/candidates/{candidate.id}",
    ]
    assert len({item.idempotency_key for item in notifications}) == 3


def test_duplicate_application_does_not_queue_more_notifications(client, vacancy_factory):
    vacancy = vacancy_factory()
    configure_school_recipients()
    data = application_data()

    first = client.post(f"/v/{vacancy.public_id}/apply", data=data)
    second = client.post(f"/v/{vacancy.public_id}/apply", data=data)

    assert first.status_code == 302
    assert second.status_code == 302
    assert db.session.scalar(select(Candidate)) is not None
    notifications = db.session.scalars(select(models.Notification)).all()
    # School email + WhatsApp alerts and one applicant acknowledgement.
    assert len(notifications) == 3


def test_application_saves_without_notification_recipients(client, vacancy_factory):
    vacancy = vacancy_factory()

    response = client.post(
        f"/v/{vacancy.public_id}/apply", data=application_data()
    )

    assert response.status_code == 302
    assert db.session.scalar(select(Candidate)) is not None
    # No school alerts without recipients; the applicant acknowledgement
    # still queues for the email the teacher provided.
    notifications = db.session.scalars(select(models.Notification)).all()
    assert len(notifications) == 1
    assert notifications[0].recipient == "seema@example.com"
    assert notifications[0].payload["kind"] == "application_ack"


def test_alert_construction_failure_rolls_back_application_when_settings_are_missing(
    app, vacancy_factory, monkeypatch
):
    vacancy = vacancy_factory()
    settings = get_settings()
    db.session.delete(settings)
    db.session.commit()
    app.config["SCHOOL_NOTIFICATION_EMAIL"] = "recruitment@example.com"

    import school_hiring.services.notifications as notification_service
    from school_hiring.services.applications import submit_application

    def fail_enqueue(**_kwargs):
        raise RuntimeError("Could not construct alert")

    monkeypatch.setattr(notification_service, "enqueue_notification", fail_enqueue)

    with app.test_request_context(), pytest.raises(
        RuntimeError, match="Could not construct alert"
    ):
        submit_application(
            vacancy=vacancy,
            name="Seema Singh",
            phone="+91 98123 45678",
            email="seema@example.com",
            qualification="B.Ed. Mathematics",
            experience="3 years",
            message="Available on weekday mornings.",
            contact_consent=True,
        )

    db.session.rollback()
    assert db.session.scalar(select(Candidate)) is None
    assert db.session.scalars(select(models.Notification)).all() == []
