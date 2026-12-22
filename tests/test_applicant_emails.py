"""Applicant-facing email notifications queued through the outbox."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

import school_hiring.models as models
from school_hiring.extensions import db
from school_hiring.models import Candidate, Demo
from school_hiring.services.candidates import schedule_demo
from school_hiring.services.school import get_settings


def application_data(**overrides):
    data = {
        "name": "Seema Singh",
        "phone": "98123 45678",
        "email": "seema@example.com",
        "qualification": "B.Ed. Mathematics",
        "experience": "3 years",
        "message": "",
        "contact_consent": "y",
        "website": "",
    }
    data.update(overrides)
    return data


def all_notifications():
    return db.session.scalars(
        select(models.Notification).order_by(models.Notification.id)
    ).all()


def by_kind(kind):
    return [n for n in all_notifications() if (n.payload or {}).get("kind") == kind]


def test_acknowledgement_queued_for_applicant_with_email(client, vacancy_factory):
    vacancy = vacancy_factory(subject="Mathematics")

    response = client.post(f"/v/{vacancy.public_id}/apply", data=application_data())

    assert response.status_code == 302
    candidate = db.session.scalar(select(Candidate))
    acks = by_kind("application_ack")
    assert len(acks) == 1
    ack = acks[0]
    assert ack.channel == "email"
    assert ack.recipient == "seema@example.com"
    assert ack.status == "pending"
    assert candidate.reference in ack.subject
    assert "Mathematics" in ack.subject
    # Bilingual body with reference, vacancy, next steps and privacy line.
    assert candidate.reference in ack.body
    assert "Mathematics Teacher" in ack.body
    assert "SD Public School" in ack.body
    assert "shortlisted" in ack.body
    assert "आवेदन" in ack.body  # Hindi section
    assert "गोपनीय" in ack.body or "निजी" in ack.body


def test_acknowledgement_queued_even_without_staff_recipients(
    client, vacancy_factory
):
    vacancy = vacancy_factory()
    settings = get_settings()
    assert not settings.notification_email

    client.post(f"/v/{vacancy.public_id}/apply", data=application_data())

    assert len(by_kind("application_ack")) == 1
    assert by_kind("school_alert") == []


def test_no_acknowledgement_without_applicant_email(client, vacancy_factory):
    vacancy = vacancy_factory()

    response = client.post(
        f"/v/{vacancy.public_id}/apply", data=application_data(email="")
    )

    assert response.status_code == 302
    assert db.session.scalar(select(Candidate)) is not None
    assert by_kind("application_ack") == []


def test_duplicate_resubmission_does_not_spam_acknowledgement(
    client, vacancy_factory
):
    vacancy = vacancy_factory()
    data = application_data()

    client.post(f"/v/{vacancy.public_id}/apply", data=data)
    client.post(f"/v/{vacancy.public_id}/apply", data=data)

    assert len(by_kind("application_ack")) == 1


def test_staff_alerts_unchanged_and_distinguishable(client, vacancy_factory):
    vacancy = vacancy_factory(subject="Mathematics")
    settings = get_settings()
    settings.notification_email = "recruitment@example.com"
    settings.contact_email = "office@example.com"
    db.session.commit()

    client.post(f"/v/{vacancy.public_id}/apply", data=application_data())

    alerts = by_kind("school_alert")
    assert len(alerts) == 1
    assert alerts[0].recipient == "recruitment@example.com"
    assert alerts[0].subject.startswith("New application")
    ack = by_kind("application_ack")[0]
    assert ack.payload.get("reply_to") == "office@example.com"
    assert ack.idempotency_key != alerts[0].idempotency_key


def test_acknowledgement_failure_rolls_back_application(
    app, vacancy_factory, monkeypatch
):
    vacancy = vacancy_factory()
    import school_hiring.services.notifications as notification_service
    from school_hiring.services.applications import submit_application

    real_enqueue = notification_service.enqueue_notification

    def fail_for_applicant(**kwargs):
        if kwargs.get("recipient") == "seema@example.com":
            raise RuntimeError("Could not construct acknowledgement")
        return real_enqueue(**kwargs)

    monkeypatch.setattr(notification_service, "enqueue_notification", fail_for_applicant)

    with app.test_request_context(), pytest.raises(
        RuntimeError, match="Could not construct acknowledgement"
    ):
        submit_application(
            vacancy=vacancy,
            name="Seema Singh",
            phone="9812345678",
            email="seema@example.com",
            qualification="B.Ed. Mathematics",
            contact_consent=True,
        )

    db.session.rollback()
    assert db.session.scalar(select(Candidate)) is None
    assert all_notifications() == []


def schedule(candidate, day=5, hour=10):
    when = datetime(2027, 1, day, hour, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    return schedule_demo(candidate, when, "in_person", "Bring original certificates.")


def test_demo_invite_queued_when_demo_scheduled(app, vacancy_factory, candidate_factory):
    vacancy = vacancy_factory(subject="Mathematics")
    candidate = candidate_factory(vacancy_id=vacancy.id)

    demo = schedule(candidate)

    invites = by_kind("demo_invite")
    assert len(invites) == 1
    invite = invites[0]
    assert invite.recipient == "seema@example.com"
    assert invite.status == "pending"
    assert candidate.reference in invite.body
    assert "Mathematics" in invite.body
    assert "05 Jan 2027" in invite.body
    assert "10:00 AM" in invite.body
    assert "SD Public School" in invite.body
    assert "Bring original certificates." in invite.body
    assert "डेमो" in invite.body  # Hindi section
    assert demo.status == "scheduled"
    assert candidate.stage == "demo_invited"


def test_no_demo_invite_without_applicant_email(app, candidate_factory):
    candidate = candidate_factory(email="")

    schedule(candidate)

    assert by_kind("demo_invite") == []
    assert db.session.scalar(select(Demo)) is not None


def test_reschedule_sends_updated_invite(app, vacancy_factory, candidate_factory):
    vacancy = vacancy_factory()
    candidate = candidate_factory(vacancy_id=vacancy.id)
    schedule(candidate, day=5)

    schedule(candidate, day=7, hour=11)

    invites = by_kind("demo_invite")
    assert len(invites) == 2
    assert "Updated" in invites[1].subject
    assert "07 Jan 2027" in invites[1].body


def test_unrelated_candidate_edit_sends_no_invite(
    app, auth_client, vacancy_factory, candidate_factory
):
    vacancy = vacancy_factory()
    candidate = candidate_factory(vacancy_id=vacancy.id)
    schedule(candidate)
    assert len(by_kind("demo_invite")) == 1

    response = auth_client.post(
        f"/staff/candidates/{candidate.id}/edit",
        data={
            "vacancy": str(vacancy.id),
            "name": candidate.name,
            "phone": candidate.phone,
            "email": candidate.email,
            "qualification": "M.Sc., B.Ed.",
            "experience": candidate.experience,
            "source": candidate.source,
            "stage": candidate.stage,
            "contact_consent": "y",
            "notes": "Updated qualification.",
        },
    )

    assert response.status_code == 302
    assert len(by_kind("demo_invite")) == 1


def test_apply_form_phone_help_matches_bare_number_behaviour(client, vacancy_factory):
    vacancy = vacancy_factory()

    response = client.get(f"/v/{vacancy.public_id}/apply")

    assert response.status_code == 200
    assert b"Include country code" not in response.data
    assert b"10-digit" in response.data
