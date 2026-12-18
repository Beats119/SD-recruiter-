from __future__ import annotations

import importlib
import json
from datetime import UTC, timedelta

import pytest

import school_hiring.services.notifications as notification_service
from school_hiring.extensions import db
from school_hiring.models import Candidate, Notification, utc_now


def make_notification(candidate: Candidate, **overrides) -> Notification:
    values = {
        "channel": "email",
        "recipient": "recruitment@example.com",
        "subject": "New application SDP-TEST",
        "body": "Teacher: Seema Singh",
        "payload": {},
        "status": "pending",
        "idempotency_key": f"test-{utc_now().timestamp()}",
    }
    values.update(overrides)
    notification = Notification(candidate=candidate, **values)
    db.session.add(notification)
    db.session.commit()
    return notification


def test_successful_delivery_marks_notification_sent(app, candidate_factory, monkeypatch):
    candidate = candidate_factory()
    notification = make_notification(candidate)

    class FakeAdapter:
        def send(self, item):
            assert item.id == notification.id
            return "provider-message-123"

    monkeypatch.setattr(
        notification_service, "get_adapter", lambda _channel: FakeAdapter(), raising=False
    )

    summary = notification_service.dispatch_pending()

    assert summary == {"sent": 1, "failed": 0}
    db.session.refresh(notification)
    assert notification.status == "sent"
    assert notification.attempts == 1
    assert notification.provider_message_id == "provider-message-123"
    assert notification.sent_at is not None
    assert notification.last_error == ""


def test_delivery_failure_preserves_application_and_schedules_retry(
    app, candidate_factory, monkeypatch
):
    candidate = candidate_factory()
    notification = make_notification(candidate)

    class FailingAdapter:
        def send(self, _item):
            raise RuntimeError("SMTP temporarily unavailable")

    monkeypatch.setattr(
        notification_service, "get_adapter", lambda _channel: FailingAdapter(), raising=False
    )
    before = utc_now()

    summary = notification_service.dispatch_pending()

    assert summary == {"sent": 0, "failed": 1}
    assert db.session.get(Candidate, candidate.id) is not None
    db.session.refresh(notification)
    assert notification.status == "pending"
    assert notification.attempts == 1
    assert "SMTP temporarily unavailable" in notification.last_error
    assert notification.next_attempt_at.replace(tzinfo=UTC) > before
    assert notification.sent_at is None


def test_final_failure_is_visible_after_five_attempts(app, candidate_factory, monkeypatch):
    candidate = candidate_factory()
    notification = make_notification(candidate, attempts=4)

    class FailingAdapter:
        def send(self, _item):
            raise RuntimeError("Provider rejected the message")

    monkeypatch.setattr(
        notification_service, "get_adapter", lambda _channel: FailingAdapter(), raising=False
    )

    notification_service.dispatch_pending()

    db.session.refresh(notification)
    assert notification.status == "failed"
    assert notification.attempts == 5
    assert "Provider rejected" in notification.last_error


def test_future_retry_is_not_sent_early(app, candidate_factory, monkeypatch):
    candidate = candidate_factory()
    notification = make_notification(
        candidate,
        attempts=1,
        next_attempt_at=utc_now() + timedelta(hours=1),
    )

    class MustNotSend:
        def send(self, _item):
            raise AssertionError("A future notification was sent early")

    monkeypatch.setattr(
        notification_service, "get_adapter", lambda _channel: MustNotSend(), raising=False
    )

    assert notification_service.dispatch_pending() == {"sent": 0, "failed": 0}
    db.session.refresh(notification)
    assert notification.status == "pending"
    assert notification.attempts == 1


def test_smtp_adapter_builds_and_sends_email(app, candidate_factory, monkeypatch):
    module = importlib.import_module("school_hiring.integrations.smtp_email")
    candidate = candidate_factory()
    notification = make_notification(candidate, subject="Application SDP-123")
    instances = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            self.host = host
            self.port = port
            self.timeout = timeout
            self.tls_started = False
            self.logged_in = False
            self.message = None
            instances.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def starttls(self):
            self.tls_started = True

        def login(self, username, password):
            self.logged_in = (username, password) == ("smtp-user", "smtp-password")

        def send_message(self, message):
            self.message = message

    monkeypatch.setattr(module.smtplib, "SMTP", FakeSMTP)
    adapter = module.SMTPEmailAdapter(
        {
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": 587,
            "SMTP_USERNAME": "smtp-user",
            "SMTP_PASSWORD": "smtp-password",
            "SMTP_FROM_EMAIL": "sender@example.com",
            "SMTP_FROM_NAME": "SDPS Hiring",
            "SMTP_USE_TLS": True,
            "SMTP_USE_SSL": False,
            "SMTP_TIMEOUT": 10,
        }
    )

    assert adapter.send(notification) == ""
    server = instances[0]
    assert (server.host, server.port, server.timeout) == ("smtp.example.com", 587, 10)
    assert server.tls_started is True
    assert server.logged_in is True
    assert server.message["To"] == "recruitment@example.com"
    assert server.message["Subject"] == "Application SDP-123"
    assert "SDPS Hiring" in server.message["From"]
    assert "Seema Singh" in server.message.get_content()


def test_whatsapp_adapter_posts_template_payload(app, candidate_factory, monkeypatch):
    module = importlib.import_module("school_hiring.integrations.whatsapp_cloud")
    candidate = candidate_factory()
    notification = make_notification(
        candidate,
        channel="whatsapp",
        recipient="919999911111",
        payload={"template_parameters": ["Seema", "Mathematics", "SDP-123", "https://school.example/application"]},
    )
    captured = {}

    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self):
            return json.dumps({"messages": [{"id": "wamid.test-123"}]}).encode()

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(module, "urlopen", fake_urlopen)
    adapter = module.WhatsAppCloudAdapter(
        {
            "WHATSAPP_API_URL": "https://graph.example.com/v1/phone-id/messages",
            "WHATSAPP_ACCESS_TOKEN": "secret-token",
            "WHATSAPP_TEMPLATE_NAME": "new_application",
            "WHATSAPP_TEMPLATE_LANGUAGE": "en_US",
            "WHATSAPP_TIMEOUT": 12,
        }
    )

    assert adapter.send(notification) == "wamid.test-123"
    request = captured["request"]
    assert captured["timeout"] == 12
    assert request.full_url == "https://graph.example.com/v1/phone-id/messages"
    assert request.get_header("Authorization") == "Bearer secret-token"
    payload = json.loads(request.data)
    assert payload["messaging_product"] == "whatsapp"
    assert payload["to"] == "919999911111"
    assert payload["type"] == "template"
    assert payload["template"]["name"] == "new_application"
    assert payload["template"]["language"] == {"code": "en_US"}
    parameters = payload["template"]["components"][0]["parameters"]
    assert [item["text"] for item in parameters] == [
        "Seema",
        "Mathematics",
        "SDP-123",
        "https://school.example/application",
    ]


def test_adapter_reports_missing_configuration(app, candidate_factory):
    module = importlib.import_module("school_hiring.integrations.smtp_email")
    integration = importlib.import_module("school_hiring.integrations")
    candidate = candidate_factory()
    notification = make_notification(candidate)
    adapter = module.SMTPEmailAdapter({})

    with pytest.raises(integration.NotificationDeliveryError, match="SMTP_HOST"):
        adapter.send(notification)
