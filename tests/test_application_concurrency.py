from __future__ import annotations

import queue
import threading

from sqlalchemy import select

import school_hiring.services.applications as application_service
from school_hiring import create_app
from school_hiring.extensions import db
from school_hiring.models import Candidate, Notification, Vacancy
from school_hiring.services.school import get_settings


def test_concurrent_duplicate_submissions_share_one_application_and_alert(
    tmp_path, monkeypatch
):
    app = create_app(
        {
            "TESTING": True,
            "APP_ENV": "testing",
            "SECRET_KEY": "concurrency-test-secret",
            "SERVER_NAME": "school.example",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'concurrent.db'}",
            "SQLALCHEMY_ENGINE_OPTIONS": {
                "pool_pre_ping": True,
                "connect_args": {"timeout": 5},
            },
            "WTF_CSRF_ENABLED": False,
            "RATELIMIT_ENABLED": False,
            "AUTO_CREATE_DB": True,
        }
    )
    with app.app_context():
        vacancy = Vacancy(
            subject="Mathematics",
            classes="Classes 6–8",
            positions=1,
            qualification="B.Ed.",
            status="open",
        )
        db.session.add(vacancy)
        db.session.flush()
        vacancy_id = vacancy.id
        settings = get_settings()
        settings.notification_email = "recruitment@example.com"
        db.session.commit()

    original_lookup = application_service.find_by_dedupe_key
    both_lookups_finished = threading.Barrier(2)
    local = threading.local()

    def synchronized_lookup(dedupe_key):
        result = original_lookup(dedupe_key)
        if not getattr(local, "waited", False):
            local.waited = True
            both_lookups_finished.wait(timeout=10)
        return result

    monkeypatch.setattr(application_service, "find_by_dedupe_key", synchronized_lookup)
    outcomes = queue.Queue()

    def submit():
        with app.app_context():
            try:
                candidate, created = application_service.submit_application(
                    vacancy=db.session.get(Vacancy, vacancy_id),
                    name="  SEEMA   Singh ",
                    phone="0091 98123 45678",
                    email="seema@example.com",
                    qualification="B.Ed. Mathematics",
                    experience="3 years",
                    message="Available on weekday mornings.",
                    contact_consent=True,
                )
                outcomes.put(("ok", candidate.public_id, created))
            except Exception as exc:  # Surface thread failures in the test assertion.
                outcomes.put(("error", type(exc).__name__, str(exc)))
            finally:
                db.session.remove()

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    assert all(not thread.is_alive() for thread in threads), "Submission thread hung"
    results = [outcomes.get_nowait() for _ in range(2)]
    assert all(result[0] == "ok" for result in results), results
    assert {result[2] for result in results} == {True, False}
    assert len({result[1] for result in results}) == 1

    with app.app_context():
        assert len(db.session.scalars(select(Candidate)).all()) == 1
        alerts = db.session.scalars(select(Notification)).all()
        # One school alert and one applicant acknowledgement, never two
        # of either, despite the concurrent duplicate submissions.
        assert len(alerts) == 2
        assert {alert.channel for alert in alerts} == {"email"}
        assert len({alert.idempotency_key for alert in alerts}) == 2
        db.session.remove()
