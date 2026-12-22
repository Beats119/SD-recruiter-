from __future__ import annotations

import hashlib

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from school_hiring.extensions import db
from school_hiring.models import Candidate


def application_form_data(**overrides):
    data = {
        "name": "Seema Singh",
        "phone": "+91 98123 45678",
        "email": "SEEMA@example.com",
        "qualification": "B.Ed. Mathematics",
        "experience": "3 years",
        "message": "I am available for a demo on weekday mornings.",
        "contact_consent": "y",
        "website": "",
    }
    data.update(overrides)
    return data


def test_apply_page_has_direct_form_and_whatsapp_fallback(client, vacancy_factory):
    vacancy = vacancy_factory(subject="Mathematics")

    response = client.get(f"/v/{vacancy.public_id}/apply")

    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert 'name="name"' in page
    assert 'name="phone"' in page
    assert 'name="qualification"' in page
    assert 'name="contact_consent"' in page
    assert "Submit application" in page
    assert "Ask on WhatsApp" in page
    assert "Mathematics Teacher" in page


def test_vacancy_page_makes_form_the_primary_action(client, vacancy_factory):
    vacancy = vacancy_factory()

    response = client.get(f"/v/{vacancy.public_id}")

    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Fill application form" in page
    assert "Ask on WhatsApp" in page
    assert f"/v/{vacancy.public_id}/apply" in page
    assert page.index("Fill application form") < page.index("Ask on WhatsApp")


def test_valid_application_is_saved_and_returns_reference(client, vacancy_factory):
    vacancy = vacancy_factory(subject="English", classes="Classes 9–10")

    response = client.post(
        f"/v/{vacancy.public_id}/apply", data=application_form_data()
    )

    assert response.status_code == 302
    candidate = db.session.scalar(select(Candidate))
    assert candidate is not None
    assert candidate.vacancy_id == vacancy.id
    assert candidate.name == "Seema Singh"
    assert candidate.phone == "919812345678"
    assert candidate.email == "seema@example.com"
    assert candidate.qualification == "B.Ed. Mathematics"
    assert candidate.experience == "3 years"
    assert candidate.message == "I am available for a demo on weekday mornings."
    assert candidate.source == "website"
    assert candidate.stage == "new"
    assert candidate.contact_consent is True
    assert candidate.reference == f"SDP-{candidate.public_id[:8].upper()}"
    assert response.headers["Location"].endswith(
        f"/application/{candidate.public_id}/confirmation"
    )

    confirmation = client.get(response.headers["Location"])
    assert confirmation.status_code == 200
    page = confirmation.get_data(as_text=True)
    assert candidate.reference in page
    assert "English Teacher" in page
    assert "919812345678" not in page
    assert "Ask on WhatsApp" in page


def test_invalid_application_is_not_saved(client, vacancy_factory):
    vacancy = vacancy_factory()
    data = application_form_data(phone="12345", qualification="")
    del data["contact_consent"]

    response = client.post(f"/v/{vacancy.public_id}/apply", data=data)

    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "10-digit" in page
    assert "This field is required" in page
    assert db.session.scalar(select(Candidate)) is None


def test_exact_duplicate_application_is_not_created_twice(client, vacancy_factory):
    vacancy = vacancy_factory()
    data = application_form_data()

    first = client.post(f"/v/{vacancy.public_id}/apply", data=data)
    second = client.post(f"/v/{vacancy.public_id}/apply", data=data)

    assert first.status_code == 302
    assert second.status_code == 302
    assert first.headers["Location"] == second.headers["Location"]
    candidates = db.session.scalars(select(Candidate)).all()
    assert len(candidates) == 1

    confirmation = client.get(second.headers["Location"])
    assert "already" in confirmation.get_data(as_text=True).lower()


def test_duplicate_detection_normalizes_name_and_phone(client, vacancy_factory):
    vacancy = vacancy_factory()
    first = client.post(
        f"/v/{vacancy.public_id}/apply", data=application_form_data()
    )
    second = client.post(
        f"/v/{vacancy.public_id}/apply",
        data=application_form_data(
            name="  seema   singh ", phone="0091 98123 45678"
        ),
    )

    assert first.status_code == 302
    assert second.status_code == 302
    assert first.headers["Location"] == second.headers["Location"]
    assert len(db.session.scalars(select(Candidate)).all()) == 1


def test_dedupe_key_is_deterministic_and_unique_in_database(client, vacancy_factory):
    vacancy = vacancy_factory()
    response = client.post(
        f"/v/{vacancy.public_id}/apply", data=application_form_data()
    )
    assert response.status_code == 302
    candidate = db.session.scalar(select(Candidate))
    expected = hashlib.sha256(
        f"{vacancy.id}:seema singh:919812345678".encode()
    ).hexdigest()
    assert candidate.dedupe_key == expected

    duplicate = Candidate(
        vacancy_id=vacancy.id,
        name="Another Name",
        phone="919999911111",
        dedupe_key=candidate.dedupe_key,
        contact_consent=True,
    )
    db.session.add(duplicate)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_privacy_notice_describes_direct_application_data(client):
    response = client.get("/privacy")

    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "application form" in page
    assert "private hiring register" in page
    assert "do not include an application form" not in page


def test_closed_vacancy_cannot_receive_applications(client, vacancy_factory):
    vacancy = vacancy_factory(status="closed")

    get_response = client.get(f"/v/{vacancy.public_id}/apply")
    post_response = client.post(
        f"/v/{vacancy.public_id}/apply", data=application_form_data()
    )

    assert get_response.status_code == 404
    assert post_response.status_code == 404
    assert db.session.scalar(select(Candidate)) is None


def test_application_without_country_code_is_stored_with_91(client, vacancy_factory):
    vacancy = vacancy_factory()

    response = client.post(
        f"/v/{vacancy.public_id}/apply",
        data=application_form_data(phone="9812345670"),
    )

    assert response.status_code == 302
    candidate = db.session.scalar(select(Candidate))
    assert candidate.phone == "919812345670"


def test_reapplication_matches_legacy_record_stored_without_country_code(
    client, vacancy_factory
):
    vacancy = vacancy_factory()
    legacy = Candidate(
        vacancy_id=vacancy.id,
        name="Seema Singh",
        phone="9812345670",
        qualification="B.Ed.",
        source="website",
        stage="new",
        contact_consent=True,
        dedupe_key=hashlib.sha256(
            f"{vacancy.id}:seema singh:9812345670".encode()
        ).hexdigest(),
    )
    db.session.add(legacy)
    db.session.commit()

    response = client.post(
        f"/v/{vacancy.public_id}/apply",
        data=application_form_data(phone="9812345670"),
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        f"/application/{legacy.public_id}/confirmation"
    )
    assert len(db.session.scalars(select(Candidate)).all()) == 1
