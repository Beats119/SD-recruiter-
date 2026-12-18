from __future__ import annotations

import pytest

from school_hiring import create_app
from school_hiring.extensions import db
from school_hiring.models import Candidate, StaffUser, Vacancy
from school_hiring.services.school import get_settings

ADMIN_EMAIL = "head@example.com"
ADMIN_PASSWORD = "test-password-123"


@pytest.fixture()
def app(tmp_path):
    database_path = tmp_path / "test.db"
    app = create_app(
        {
            "TESTING": True,
            "APP_ENV": "testing",
            "SECRET_KEY": "test-secret-key",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database_path}",
            "WTF_CSRF_ENABLED": False,
            "RATELIMIT_ENABLED": False,
            "SESSION_COOKIE_SECURE": False,
            "AUTO_CREATE_DB": True,
            "SCHOOL_TIMEZONE": "Asia/Kolkata",
        }
    )
    with app.app_context():
        settings = get_settings()
        settings.whatsapp_number = "919876543210"
        admin = StaffUser(name="Asha Verma", email=ADMIN_EMAIL, active=True)
        admin.set_password(ADMIN_PASSWORD)
        db.session.add(admin)
        db.session.commit()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def credentials():
    return {"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}


@pytest.fixture()
def login(client, credentials):
    def do_login(email: str | None = None, password: str | None = None):
        return client.post(
            "/staff/login",
            data={
                "email": email or credentials["email"],
                "password": password or credentials["password"],
            },
        )

    return do_login


@pytest.fixture()
def auth_client(client, login):
    response = login()
    assert response.status_code == 302
    return client


@pytest.fixture()
def vacancy_factory(app):
    def make_vacancy(**overrides):
        values = {
            "subject": "Mathematics",
            "classes": "Classes 6–8",
            "positions": 2,
            "qualification": "B.Ed. and M.Sc. Mathematics",
            "experience": "2+ years",
            "salary_range": "Discuss during demo",
            "description": "Teach mathematics and support student learning.",
            "status": "open",
        }
        values.update(overrides)
        vacancy = Vacancy(**values)
        db.session.add(vacancy)
        db.session.commit()
        return vacancy

    return make_vacancy


@pytest.fixture()
def candidate_factory(app):
    def make_candidate(**overrides):
        values = {
            "name": "Seema Singh",
            "phone": "919812345678",
            "email": "seema@example.com",
            "qualification": "B.Ed.",
            "experience": "3 years",
            "source": "whatsapp",
            "stage": "new",
            "contact_consent": True,
            "notes": "Initial test note",
        }
        values.update(overrides)
        candidate = Candidate(**values)
        db.session.add(candidate)
        db.session.commit()
        return candidate

    return make_candidate
