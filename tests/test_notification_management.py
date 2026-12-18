from __future__ import annotations

from sqlalchemy import select

import school_hiring.services.notifications as notification_service
from school_hiring.extensions import db
from school_hiring.models import Notification, utc_now
from school_hiring.services.school import get_settings


def settings_data(**overrides):
    data = {
        "school_name": "SD Public School",
        "location": "Nakahara, Mirzapur",
        "whatsapp_number": "+91 98765 43210",
        "contact_email": "school@example.com",
        "notification_email": "RECRUITMENT@example.com",
        "notification_whatsapp_number": "+91 99999 11111",
        "about": "Welcome teachers.",
    }
    data.update(overrides)
    return data


def make_notification(candidate, **overrides):
    values = {
        "channel": "email",
        "recipient": "recruitment@example.com",
        "subject": "New application",
        "body": "Application details",
        "payload": {},
        "status": "failed",
        "idempotency_key": f"management-{utc_now().timestamp()}",
        "attempts": 5,
        "last_error": "Provider unavailable",
    }
    values.update(overrides)
    notification = Notification(candidate=candidate, **values)
    db.session.add(notification)
    db.session.commit()
    return notification


def test_settings_save_private_notification_recipients(auth_client):
    response = auth_client.post("/staff/settings", data=settings_data())

    assert response.status_code == 302
    db.session.expire_all()
    settings = get_settings()
    assert settings.notification_email == "recruitment@example.com"
    assert settings.notification_whatsapp_number == "919999911111"
    assert settings.contact_email == "school@example.com"


def test_settings_reject_invalid_notification_whatsapp(auth_client):
    response = auth_client.post(
        "/staff/settings",
        data=settings_data(notification_whatsapp_number="12345"),
    )

    assert response.status_code == 200
    assert "8–15 digits" in response.get_data(as_text=True)
    db.session.expire_all()
    assert get_settings().notification_whatsapp_number == ""


def test_settings_show_integration_status_without_revealing_secrets(auth_client, app):
    app.config.update(
        SMTP_HOST="smtp.example.com",
        SMTP_FROM_EMAIL="sender@example.com",
        WHATSAPP_API_URL="https://graph.example.com/messages",
        WHATSAPP_ACCESS_TOKEN="never-display-this-token",
        WHATSAPP_TEMPLATE_NAME="new_application",
    )

    response = auth_client.get("/staff/settings")

    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Delivery configuration" in page
    assert "Configured" in page
    assert "never-display-this-token" not in page


def test_candidate_profile_shows_message_reference_and_delivery(
    auth_client, candidate_factory
):
    candidate = candidate_factory(
        source="website", message="Available for a demo on Monday."
    )
    notification = make_notification(
        candidate, status="sent", attempts=1, last_error=""
    )
    notification.sent_at = utc_now()
    db.session.commit()

    response = auth_client.get(f"/staff/candidates/{candidate.id}")

    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert candidate.reference in page
    assert "Available for a demo on Monday." in page
    assert "Notification delivery" in page
    assert "Sent" in page
    assert "recruitment@example.com" in page


def test_notification_center_lists_failed_delivery(auth_client, candidate_factory):
    candidate = candidate_factory()
    notification = make_notification(candidate)

    response = auth_client.get("/staff/notifications")

    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Notification center" in page
    assert candidate.name in page
    assert "Failed" in page
    assert "Provider unavailable" in page
    assert f"/staff/notifications/{notification.id}/retry" in page


def test_retry_requeues_existing_notification_without_duplicate(
    auth_client, candidate_factory
):
    candidate = candidate_factory()
    notification = make_notification(candidate)
    original_key = notification.idempotency_key

    response = auth_client.post(f"/staff/notifications/{notification.id}/retry")

    assert response.status_code == 302
    db.session.refresh(notification)
    assert notification.status == "pending"
    assert notification.attempts == 0
    assert notification.last_error == ""
    assert notification.idempotency_key == original_key
    assert notification.next_attempt_at.replace(tzinfo=utc_now().tzinfo) <= utc_now()
    assert len(db.session.scalars(select(Notification)).all()) == 1


def test_process_notifications_cli(app, monkeypatch):
    captured = {}

    def fake_dispatch(limit):
        captured["limit"] = limit
        return {"sent": 2, "failed": 1}

    monkeypatch.setattr(
        notification_service, "dispatch_pending", fake_dispatch, raising=False
    )

    result = app.test_cli_runner().invoke(
        args=["process-notifications", "--limit", "7"]
    )

    assert result.exit_code == 0, result.output
    assert captured["limit"] == 7
    assert "Sent: 2, failed: 1" in result.output


def test_notification_worker_once_cli(app, monkeypatch):
    monkeypatch.setattr(
        notification_service,
        "dispatch_pending",
        lambda limit: {"sent": 0, "failed": 0},
        raising=False,
    )

    result = app.test_cli_runner().invoke(args=["run-notification-worker", "--once"])

    assert result.exit_code == 0, result.output
    assert "Sent: 0, failed: 0" in result.output


def test_worker_uses_configured_poll_interval_and_stops_cleanly(app, monkeypatch):
    import school_hiring.cli as cli_module

    app.config["NOTIFICATION_POLL_INTERVAL"] = 7
    monkeypatch.setattr(
        notification_service,
        "dispatch_pending",
        lambda limit: {"sent": 0, "failed": 0},
        raising=False,
    )
    sleeps = []

    def stop_after_first_sleep(seconds):
        sleeps.append(seconds)
        raise KeyboardInterrupt

    monkeypatch.setattr(cli_module.time, "sleep", stop_after_first_sleep)

    result = app.test_cli_runner().invoke(args=["run-notification-worker"])

    assert result.exit_code == 0, result.output
    assert sleeps == [7]
    assert "worker stopped" in result.output.lower()
