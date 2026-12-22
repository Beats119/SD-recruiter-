from __future__ import annotations

import html
import re
from datetime import UTC, datetime

import pytest

from school_hiring import create_app
from school_hiring.extensions import db
from school_hiring.models import Candidate, Demo, StaffUser
from school_hiring.routes.auth import safe_staff_target


def csrf_token_from(response, field_name: str = "csrf_token") -> str:
    match = re.search(
        rf'<input[^>]*name="{re.escape(field_name)}"[^>]*value="([^"]+)"',
        response.get_data(as_text=True),
    )
    assert match is not None, f"No CSRF field named {field_name} was rendered"
    return html.unescape(match.group(1))


def test_staff_pages_require_login(client):
    response = client.get("/staff")
    assert response.status_code == 302
    assert "/staff/login" in response.headers["Location"]
    assert "next=" in response.headers["Location"]


def test_invalid_login_does_not_authenticate(client, login):
    response = login(password="definitely-wrong")
    assert response.status_code == 200
    assert b"Email or password is incorrect" in response.data
    assert client.get("/staff").status_code == 302


def test_valid_login_opens_private_dashboard(client, login):
    response = login()
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/staff")

    dashboard = client.get("/staff")
    assert dashboard.status_code == 200
    assert b"Good to see you, Asha" in dashboard.data
    assert dashboard.headers["Cache-Control"] == "no-store"


def test_logout_is_post_only_and_clears_session(auth_client):
    assert auth_client.get("/staff/logout").status_code == 405
    response = auth_client.post("/staff/logout")
    assert response.status_code == 302
    assert auth_client.get("/staff").status_code == 302


def test_login_rejects_external_redirect(client, login):
    response = client.post(
        "/staff/login?next=https%3A%2F%2Fevil.example%2Fsteal",
        data={"email": "head@example.com", "password": "test-password-123"},
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/staff")
    assert "evil.example" not in response.headers["Location"]


def test_safe_staff_target_allows_only_local_staff_paths():
    assert safe_staff_target("/staff/candidates?q=math") == "/staff/candidates?q=math"
    assert safe_staff_target("https://evil.example/staff") is None
    assert safe_staff_target("//evil.example/staff") is None
    assert safe_staff_target("/public") is None


def test_csrf_is_enforced_when_enabled(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "APP_ENV": "testing",
            "SECRET_KEY": "csrf-test-secret",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'csrf.db'}",
            "WTF_CSRF_ENABLED": True,
            "RATELIMIT_ENABLED": False,
            "AUTO_CREATE_DB": True,
        }
    )
    response = app.test_client().post(
        "/staff/login",
        data={"email": "head@example.com", "password": "test-password-123"},
    )
    assert response.status_code == 400
    assert b"form expired or was invalid" in response.data


def test_real_csrf_login_and_prefixed_demo_outcome(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "APP_ENV": "testing",
            "SECRET_KEY": "csrf-test-secret",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'valid-csrf.db'}",
            "WTF_CSRF_ENABLED": True,
            "RATELIMIT_ENABLED": False,
            "AUTO_CREATE_DB": True,
            "SCHOOL_TIMEZONE": "Asia/Kolkata",
        }
    )
    with app.app_context():
        admin = StaffUser(name="CSRF Admin", email="csrf@example.com", active=True)
        admin.set_password("test-password-123")
        candidate = Candidate(
            name="CSRF Teacher", phone="919876543210", contact_consent=True
        )
        demo = Demo(
            candidate=candidate,
            scheduled_for=datetime(2030, 1, 15, 5, 0, tzinfo=UTC),
            mode="in_person",
        )
        db.session.add_all([admin, candidate, demo])
        db.session.commit()
        candidate_id = candidate.id
        demo_id = demo.id

    client = app.test_client()
    login_page = client.get("/staff/login")
    login_token = csrf_token_from(login_page)
    login_response = client.post(
        "/staff/login",
        data={
            "email": "csrf@example.com",
            "password": "test-password-123",
            "csrf_token": login_token,
        },
    )
    assert login_response.status_code == 302

    detail_page = client.get(f"/staff/candidates/{candidate_id}")
    assert detail_page.status_code == 200
    outcome_token = csrf_token_from(detail_page, f"outcome-{demo_id}-csrf_token")
    outcome_response = client.post(
        f"/staff/demos/{demo_id}/outcome",
        data={
            f"outcome-{demo_id}-csrf_token": outcome_token,
            f"outcome-{demo_id}-outcome": "completed",
            f"outcome-{demo_id}-feedback": "Valid CSRF test",
        },
    )
    assert outcome_response.status_code == 302
    with app.app_context():
        assert db.session.get(Candidate, candidate_id).stage == "demo_completed"
        assert db.session.get(Demo, demo_id).feedback == "Valid CSRF test"


def test_production_rejects_short_secret_key(tmp_path):
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(
            {
                "APP_ENV": "production",
                "SECRET_KEY": "too-short",
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'production.db'}",
            }
        )


def _rate_limited_client(tmp_path, remote_addr):
    app = create_app(
        {
            "TESTING": True,
            "APP_ENV": "testing",
            "SECRET_KEY": "ratelimit-test-secret",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'ratelimit.db'}",
            "WTF_CSRF_ENABLED": False,
            "RATELIMIT_ENABLED": True,
            "AUTO_CREATE_DB": True,
        }
    )
    with app.app_context():
        admin = StaffUser(name="Asha Verma", email="head@example.com", active=True)
        admin.set_password("test-password-123")
        db.session.add(admin)
        db.session.commit()
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = remote_addr
    return client


def test_login_page_views_do_not_consume_rate_limit(tmp_path):
    client = _rate_limited_client(tmp_path, "10.10.0.1")

    for _ in range(8):
        assert client.get("/staff/login").status_code == 200

    response = client.post(
        "/staff/login",
        data={"email": "head@example.com", "password": "test-password-123"},
    )
    assert response.status_code == 302


def test_successful_logins_do_not_consume_rate_limit(tmp_path):
    client = _rate_limited_client(tmp_path, "10.10.0.2")

    for _ in range(6):
        response = client.post(
            "/staff/login",
            data={"email": "head@example.com", "password": "test-password-123"},
        )
        assert response.status_code == 302
        assert client.post("/staff/logout").status_code == 302


def test_repeated_failed_logins_are_throttled(tmp_path):
    client = _rate_limited_client(tmp_path, "10.10.0.3")

    for _ in range(5):
        response = client.post(
            "/staff/login",
            data={"email": "head@example.com", "password": "wrong-password"},
        )
        assert response.status_code == 200

    response = client.post(
        "/staff/login",
        data={"email": "head@example.com", "password": "wrong-password"},
    )
    assert response.status_code == 429
    # Viewing the page is still allowed; only attempts are throttled.
    assert client.get("/staff/login").status_code == 200


def test_unknown_email_still_verifies_a_password_hash(client, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "school_hiring.routes.auth.check_password_hash",
        lambda password_hash, password: calls.append(password_hash) or False,
        raising=False,
    )

    response = client.post(
        "/staff/login",
        data={"email": "nobody@example.com", "password": "whatever-123"},
    )

    assert response.status_code == 200
    assert b"Email or password is incorrect" in response.data
    assert len(calls) == 1
