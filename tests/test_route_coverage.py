"""Dummy-data route matrix and an inventory guard for future route additions.

The inventory check prompts developers to add coverage for new routes; it is not
claimed as exhaustive input fuzzing, a penetration test, or live-provider proof.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from school_hiring import create_app
from school_hiring.extensions import db
from school_hiring.models import Candidate, Demo, Notification, StaffUser, Vacancy
from school_hiring.routes import public as public_routes

PRIVATE_ROUTES = [
    ("GET", "/staff"),
    ("GET", "/staff/vacancies"),
    ("GET", "/staff/vacancies/new"),
    ("POST", "/staff/vacancies/new"),
    ("GET", "/staff/vacancies/1"),
    ("GET", "/staff/vacancies/1/edit"),
    ("POST", "/staff/vacancies/1/edit"),
    ("GET", "/staff/candidates"),
    ("GET", "/staff/candidates/new"),
    ("POST", "/staff/candidates/new"),
    ("GET", "/staff/candidates/1"),
    ("GET", "/staff/candidates/1/edit"),
    ("POST", "/staff/candidates/1/edit"),
    ("POST", "/staff/candidates/1/delete"),
    ("POST", "/staff/candidates/1/stage"),
    ("POST", "/staff/candidates/1/demos"),
    ("POST", "/staff/demos/1/outcome"),
    ("GET", "/staff/notifications"),
    ("POST", "/staff/notifications/1/retry"),
    ("GET", "/staff/settings"),
    ("POST", "/staff/settings"),
]

MISSING_RECORD_ROUTES = [
    ("GET", "/staff/vacancies/9999"),
    ("GET", "/staff/vacancies/9999/edit"),
    ("POST", "/staff/vacancies/9999/edit"),
    ("GET", "/staff/candidates/9999"),
    ("GET", "/staff/candidates/9999/edit"),
    ("POST", "/staff/candidates/9999/edit"),
    ("POST", "/staff/candidates/9999/delete"),
    ("POST", "/staff/candidates/9999/stage"),
    ("POST", "/staff/candidates/9999/demos"),
    ("POST", "/staff/demos/9999/outcome"),
    ("POST", "/staff/notifications/9999/retry"),
]

EXPECTED_APPLICATION_ROUTES = {
    ("/", "public.index"): {"GET"},
    ("/application/<public_id>/confirmation", "public.application_confirmation"): {"GET"},
    ("/health", "public.health"): {"GET"},
    ("/privacy", "public.privacy"): {"GET"},
    ("/staff", "staff.dashboard"): {"GET"},
    ("/staff/candidates", "staff.candidates"): {"GET"},
    ("/staff/candidates/<int:candidate_id>", "staff.candidate_detail"): {"GET"},
    ("/staff/candidates/<int:candidate_id>/delete", "staff.candidate_delete"): {"POST"},
    ("/staff/candidates/<int:candidate_id>/demos", "staff.candidate_demo_new"): {"POST"},
    ("/staff/candidates/<int:candidate_id>/edit", "staff.candidate_edit"): {"GET", "POST"},
    ("/staff/candidates/<int:candidate_id>/stage", "staff.candidate_stage"): {"POST"},
    ("/staff/candidates/new", "staff.candidate_new"): {"GET", "POST"},
    ("/staff/demos/<int:demo_id>/outcome", "staff.demo_outcome"): {"POST"},
    ("/staff/login", "auth.login"): {"GET", "POST"},
    ("/staff/logout", "auth.logout"): {"POST"},
    ("/staff/notifications", "staff.notifications"): {"GET"},
    ("/staff/notifications/<int:notification_id>/retry", "staff.notification_retry"): {"POST"},
    ("/staff/settings", "staff.settings"): {"GET", "POST"},
    ("/staff/vacancies", "staff.vacancies"): {"GET"},
    ("/staff/vacancies/<int:vacancy_id>", "staff.vacancy_detail"): {"GET"},
    ("/staff/vacancies/<int:vacancy_id>/edit", "staff.vacancy_edit"): {"GET", "POST"},
    ("/staff/vacancies/new", "staff.vacancy_new"): {"GET", "POST"},
    ("/v/<public_id>", "public.vacancy"): {"GET"},
    ("/v/<public_id>/apply", "public.apply"): {"GET", "POST"},
    ("/v/<public_id>/poster", "public.poster"): {"GET"},
    ("/v/<public_id>/qr.png", "public.vacancy_qr"): {"GET"},
}


def vacancy_data(**overrides):
    data = {
        "subject": "Dummy Science",
        "classes": "Classes 6–8",
        "positions": "2",
        "qualification": "B.Ed. Science",
        "experience": "Two years",
        "salary_range": "Dummy range",
        "description": "Dummy vacancy description",
        "status": "open",
    }
    data.update(overrides)
    return data


def candidate_data(vacancy_id: int, **overrides):
    data = {
        "vacancy": str(vacancy_id),
        "name": "Dummy Teacher",
        "phone": "+91 98123 45678",
        "email": "DUMMY@example.com",
        "qualification": "B.Ed.",
        "experience": "Three years",
        "source": "whatsapp",
        "stage": "new",
        "contact_consent": "y",
        "notes": "Dummy private note",
    }
    data.update(overrides)
    return data


def application_data(**overrides):
    data = {
        "name": "Dummy Applicant",
        "phone": "+91 98123 45678",
        "email": "applicant@example.com",
        "qualification": "B.Ed.",
        "experience": "Two years",
        "message": "Dummy availability",
        "contact_consent": "y",
        "website": "",
    }
    data.update(overrides)
    return data


def test_route_inventory_matches_reviewed_dummy_data_matrix(app):
    actual = {
        (rule.rule, rule.endpoint): rule.methods - {"HEAD", "OPTIONS"}
        for rule in app.url_map.iter_rules()
        if rule.endpoint != "static"
    }

    assert actual == EXPECTED_APPLICATION_ROUTES


@pytest.mark.parametrize(("method", "path"), PRIVATE_ROUTES)
def test_every_staff_route_requires_login(client, method, path):
    response = client.open(path, method=method)

    assert response.status_code == 302
    assert "/staff/login" in response.headers["Location"]
    assert "next=" in response.headers["Location"]


def test_vacancy_list_detail_and_form_pages_with_dummy_data(auth_client, vacancy_factory):
    open_vacancy = vacancy_factory(subject="Dummy Mathematics")
    vacancy_factory(subject="Dummy Closed Science", status="closed")

    all_vacancies = auth_client.get("/staff/vacancies")
    assert all_vacancies.status_code == 200
    assert b"Dummy Mathematics" in all_vacancies.data
    assert b"Dummy Closed Science" in all_vacancies.data

    filtered = auth_client.get("/staff/vacancies?status=open")
    assert filtered.status_code == 200
    assert b"Dummy Mathematics" in filtered.data
    assert b"Dummy Closed Science" not in filtered.data

    new_page = auth_client.get("/staff/vacancies/new")
    assert new_page.status_code == 200
    assert b"Add a teaching vacancy" in new_page.data
    assert b'name="positions"' in new_page.data

    detail = auth_client.get(f"/staff/vacancies/{open_vacancy.id}")
    assert detail.status_code == 200
    assert b"Open poster" in detail.data

    edit = auth_client.get(f"/staff/vacancies/{open_vacancy.id}/edit")
    assert edit.status_code == 200
    assert b"Edit vacancy" in edit.data
    assert b"Dummy Mathematics" in edit.data


def test_vacancy_edit_rejects_invalid_dummy_values(auth_client, vacancy_factory):
    vacancy = vacancy_factory(subject="Original Dummy Subject", positions=2)

    response = auth_client.post(
        f"/staff/vacancies/{vacancy.id}/edit",
        data=vacancy_data(subject="", positions="0", status="not-a-status"),
    )

    assert response.status_code == 200
    db.session.refresh(vacancy)
    assert vacancy.subject == "Original Dummy Subject"
    assert vacancy.positions == 2
    assert vacancy.status == "open"


def test_candidate_list_new_and_edit_pages_with_dummy_data(
    auth_client, candidate_factory, vacancy_factory
):
    vacancy = vacancy_factory(subject="Dummy Hindi")
    candidate = candidate_factory(name="Dummy Page Teacher", vacancy=vacancy)

    listing = auth_client.get("/staff/candidates")
    assert listing.status_code == 200
    assert b"Dummy Page Teacher" in listing.data

    new_page = auth_client.get(f"/staff/candidates/new?vacancy={vacancy.id}")
    assert new_page.status_code == 200
    assert b"Add a teacher" in new_page.data
    assert b"Dummy Hindi" in new_page.data
    assert b"selected" in new_page.data

    edit_page = auth_client.get(f"/staff/candidates/{candidate.id}/edit")
    assert edit_page.status_code == 200
    assert b"Edit teacher details" in edit_page.data
    assert b"Dummy Page Teacher" in edit_page.data
    assert b"919812345678" in edit_page.data


def test_candidate_edit_updates_and_normalizes_dummy_record(
    auth_client, candidate_factory, vacancy_factory
):
    original_vacancy = vacancy_factory(subject="Dummy Mathematics")
    new_vacancy = vacancy_factory(subject="Dummy English")
    candidate = candidate_factory(
        vacancy=original_vacancy,
        name="Original Dummy Name",
        source="whatsapp",
        stage="new",
    )
    original_public_id = candidate.public_id

    response = auth_client.post(
        f"/staff/candidates/{candidate.id}/edit",
        data=candidate_data(
            new_vacancy.id,
            name="  Edited Dummy Name  ",
            phone="0091 99999 11111",
            email="EDITED@EXAMPLE.COM",
            source="referral",
            stage="under_review",
            notes="Edited dummy private note",
        ),
    )

    assert response.status_code == 302
    db.session.refresh(candidate)
    assert candidate.name == "Edited Dummy Name"
    assert candidate.phone == "919999911111"
    assert candidate.email == "edited@example.com"
    assert candidate.vacancy_id == new_vacancy.id
    assert candidate.source == "referral"
    assert candidate.stage == "under_review"
    assert candidate.notes == "Edited dummy private note"
    assert candidate.public_id == original_public_id
    assert candidate.dedupe_key is None


def test_candidate_edit_rejects_invalid_dummy_data_without_changes(
    auth_client, candidate_factory, vacancy_factory
):
    vacancy = vacancy_factory()
    candidate = candidate_factory(vacancy=vacancy, name="Unchanged Dummy", phone="919812345678")

    response = auth_client.post(
        f"/staff/candidates/{candidate.id}/edit",
        data=candidate_data(vacancy.id, name="", phone="12345"),
    )

    assert response.status_code == 200
    db.session.refresh(candidate)
    assert candidate.name == "Unchanged Dummy"
    assert candidate.phone == "919812345678"


@pytest.mark.parametrize(("method", "path"), MISSING_RECORD_ROUTES)
def test_missing_staff_records_return_404(auth_client, method, path):
    response = auth_client.open(path, method=method)

    assert response.status_code == 404


def test_invalid_stage_demo_and_outcome_do_not_change_dummy_records(auth_client, candidate_factory):
    candidate = candidate_factory(stage="new")

    invalid_stage = auth_client.post(
        f"/staff/candidates/{candidate.id}/stage",
        data={"stage": "not-a-stage", "note": "Dummy invalid note"},
    )
    assert invalid_stage.status_code == 400
    db.session.refresh(candidate)
    assert candidate.stage == "new"
    assert "Dummy invalid note" not in candidate.notes

    invalid_demo = auth_client.post(
        f"/staff/candidates/{candidate.id}/demos",
        data={"scheduled_for": "", "mode": "not-a-mode", "details": "Dummy"},
    )
    assert invalid_demo.status_code == 400
    assert db.session.scalar(select(Demo)) is None

    demo = Demo(
        candidate=candidate,
        scheduled_for=datetime(2030, 1, 15, 5, 0, tzinfo=UTC),
        mode="in_person",
    )
    db.session.add(demo)
    db.session.commit()

    invalid_outcome = auth_client.post(
        f"/staff/demos/{demo.id}/outcome",
        data={
            f"outcome-{demo.id}-outcome": "not-an-outcome",
            f"outcome-{demo.id}-feedback": "Dummy invalid feedback",
        },
    )
    assert invalid_outcome.status_code == 400
    db.session.refresh(demo)
    db.session.refresh(candidate)
    assert demo.status == "scheduled"
    assert demo.outcome is None
    assert candidate.stage == "new"


def test_notification_retry_rejects_non_failed_dummy_notification(auth_client, candidate_factory):
    candidate = candidate_factory()
    notification = Notification(
        candidate=candidate,
        channel="email",
        recipient="dummy@example.com",
        idempotency_key="dummy-sent-retry",
        status="sent",
        attempts=1,
    )
    db.session.add(notification)
    db.session.commit()

    response = auth_client.post(f"/staff/notifications/{notification.id}/retry")

    assert response.status_code == 302
    db.session.refresh(notification)
    assert notification.status == "sent"
    assert notification.attempts == 1


def test_public_confirmation_rejects_missing_manual_and_orphan_records(
    client, candidate_factory, vacancy_factory
):
    assert client.get("/application/not-real/confirmation").status_code == 404

    vacancy = vacancy_factory()
    manual = candidate_factory(vacancy=vacancy, source="whatsapp")
    assert client.get(f"/application/{manual.public_id}/confirmation").status_code == 404

    orphan = candidate_factory(source="website", vacancy=None)
    assert client.get(f"/application/{orphan.public_id}/confirmation").status_code == 404


def test_health_failure_is_safe_and_rolls_back(client, monkeypatch):
    class BrokenSession:
        rolled_back = False

        def execute(self, *_args, **_kwargs):
            raise SQLAlchemyError("dummy private database details")

        def rollback(self):
            self.rolled_back = True

    session = BrokenSession()
    monkeypatch.setattr(public_routes, "db", SimpleNamespace(session=session))

    response = client.get("/health")

    assert response.status_code == 503
    assert response.get_json() == {"status": "unavailable"}
    assert b"dummy private database details" not in response.data
    assert session.rolled_back is True


def test_application_honeypot_rejects_dummy_bot_without_saving(client, vacancy_factory):
    vacancy = vacancy_factory()

    response = client.post(
        f"/v/{vacancy.public_id}/apply",
        data=application_data(website="https://spam.invalid"),
    )

    assert response.status_code == 200
    assert db.session.scalar(select(Candidate)) is None


def test_application_request_size_limit_rejects_oversized_dummy_post(client, vacancy_factory):
    vacancy = vacancy_factory()

    response = client.post(
        f"/v/{vacancy.public_id}/apply",
        data=application_data(message="x" * (64 * 1024)),
    )

    assert response.status_code == 413
    assert db.session.scalar(select(Candidate)) is None


def test_inactive_dummy_staff_account_cannot_login(client, credentials):
    staff = db.session.scalar(select(StaffUser).where(StaffUser.email == credentials["email"]))
    staff.active = False
    db.session.commit()

    response = client.post("/staff/login", data=credentials)

    assert response.status_code == 200
    assert b"Email or password is incorrect" in response.data
    assert client.get("/staff").status_code == 302


def test_local_login_next_and_authenticated_login_redirect(client, credentials):
    response = client.post(
        "/staff/login?next=%2Fstaff%2Fcandidates%3Fq%3Ddummy",
        data=credentials,
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/staff/candidates?q=dummy")

    login_page = client.get("/staff/login")
    assert login_page.status_code == 302
    assert login_page.headers["Location"].endswith("/staff")


def test_anonymous_logout_is_safe(client):
    response = client.post("/staff/logout")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")


@pytest.fixture()
def rate_limit_app(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "APP_ENV": "testing",
            "SECRET_KEY": "rate-limit-test-secret",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'limits.db'}",
            "WTF_CSRF_ENABLED": False,
            "RATELIMIT_ENABLED": True,
            "RATELIMIT_STORAGE_URI": "memory://",
            "SESSION_COOKIE_SECURE": False,
            "AUTO_CREATE_DB": True,
        }
    )
    with app.app_context():
        yield app
        db.session.remove()
        db.drop_all()


def test_login_rate_limit_rejects_sixth_dummy_attempt(rate_limit_app):
    client = rate_limit_app.test_client()
    statuses = []
    for _attempt in range(6):
        response = client.post(
            "/staff/login",
            data={"email": "nobody@example.com", "password": "dummy-password"},
            environ_overrides={"REMOTE_ADDR": "10.23.0.1"},
        )
        statuses.append(response.status_code)

    assert statuses == [200, 200, 200, 200, 200, 429]


def test_application_rate_limit_rejects_eleventh_dummy_post(rate_limit_app):
    vacancy = Vacancy(
        subject="Dummy Limited Vacancy",
        classes="Classes 1–5",
        positions=1,
        status="open",
    )
    db.session.add(vacancy)
    db.session.commit()
    client = rate_limit_app.test_client()

    statuses = []
    for _attempt in range(11):
        response = client.post(
            f"/v/{vacancy.public_id}/apply",
            data={},
            environ_overrides={"REMOTE_ADDR": "10.23.0.2"},
        )
        statuses.append(response.status_code)

    assert statuses == [200] * 10 + [429]
    assert db.session.scalar(select(Candidate)) is None
