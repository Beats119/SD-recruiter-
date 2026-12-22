from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select

from school_hiring.extensions import db
from school_hiring.models import Candidate, Demo, Vacancy
from school_hiring.services.school import get_settings
from school_hiring.timeutils import to_school_time


def vacancy_form_data(**overrides):
    data = {
        "subject": "Hindi",
        "classes": "Classes 6–8",
        "positions": "1",
        "qualification": "B.Ed. Hindi",
        "experience": "Freshers welcome",
        "salary_range": "",
        "description": "Teach Hindi and encourage reading.",
        "status": "open",
    }
    data.update(overrides)
    return data


def candidate_form_data(vacancy_id: int, **overrides):
    data = {
        "vacancy": str(vacancy_id),
        "name": "Seema Singh",
        "phone": "+91 98123 45678",
        "email": "SEEMA@example.com",
        "qualification": "B.Ed.",
        "experience": "3 years",
        "source": "whatsapp",
        "stage": "new",
        "contact_consent": "y",
        "notes": "Spoke to the head of school.",
    }
    data.update(overrides)
    return data


def test_staff_can_publish_and_close_vacancy(auth_client):
    response = auth_client.post("/staff/vacancies/new", data=vacancy_form_data())
    assert response.status_code == 302

    vacancy = db.session.scalar(select(Vacancy).where(Vacancy.subject == "Hindi"))
    assert vacancy is not None
    assert vacancy.positions == 1
    assert vacancy.salary_range == ""
    public = auth_client.get(f"/v/{vacancy.public_id}")
    assert public.status_code == 200
    assert b"Hindi Teacher" in public.data

    response = auth_client.post(
        f"/staff/vacancies/{vacancy.id}/edit",
        data=vacancy_form_data(status="filled", salary_range="Not published"),
    )
    assert response.status_code == 302
    assert vacancy.status == "filled"
    assert auth_client.get(f"/v/{vacancy.public_id}").status_code == 404


def test_optional_vacancy_fields_may_be_omitted(auth_client):
    data = vacancy_form_data()
    for field in ("qualification", "experience", "salary_range", "description"):
        del data[field]
    response = auth_client.post("/staff/vacancies/new", data=data)
    assert response.status_code == 302
    vacancy = db.session.scalar(select(Vacancy).where(Vacancy.subject == "Hindi"))
    assert vacancy.qualification == ""
    assert vacancy.description == ""


def test_candidate_creation_normalizes_contact_details(auth_client, vacancy_factory):
    vacancy = vacancy_factory()
    response = auth_client.post(
        "/staff/candidates/new", data=candidate_form_data(vacancy.id)
    )
    assert response.status_code == 302

    candidate = db.session.scalar(select(Candidate).where(Candidate.name == "Seema Singh"))
    assert candidate is not None
    assert candidate.phone == "919812345678"
    assert candidate.email == "seema@example.com"
    assert candidate.vacancy_id == vacancy.id
    assert candidate.contact_consent is True

    detail = auth_client.get(f"/staff/candidates/{candidate.id}")
    assert detail.status_code == 200
    assert b"Private staff notes" in detail.data
    assert b"wa.me/919812345678" in detail.data


def test_candidate_requires_contact_permission(auth_client, vacancy_factory):
    vacancy = vacancy_factory()
    data = candidate_form_data(vacancy.id)
    del data["contact_consent"]
    response = auth_client.post("/staff/candidates/new", data=data)
    assert response.status_code == 200
    assert b"This field is required" in response.data
    assert db.session.scalar(select(Candidate)) is None


def test_demo_schedule_and_outcome_update_candidate(auth_client, candidate_factory):
    candidate = candidate_factory()
    response = auth_client.post(
        f"/staff/candidates/{candidate.id}/demos",
        data={
            "scheduled_for": "2030-01-15T10:30",
            "mode": "in_person",
            "details": "Class 7, Room 2",
        },
    )
    assert response.status_code == 302

    demo = db.session.scalar(select(Demo).where(Demo.candidate_id == candidate.id))
    assert demo is not None
    assert demo.status == "scheduled"
    assert candidate.stage == "demo_invited"
    local_time = to_school_time(demo.scheduled_for)
    assert (local_time.year, local_time.month, local_time.day) == (2030, 1, 15)
    assert (local_time.hour, local_time.minute) == (10, 30)
    assert local_time.utcoffset().total_seconds() == 5.5 * 3600

    response = auth_client.post(
        f"/staff/demos/{demo.id}/outcome",
        data={
            f"outcome-{demo.id}-outcome": "selected",
            f"outcome-{demo.id}-feedback": "Clear explanation and good class control.",
        },
    )
    assert response.status_code == 302
    assert demo.status == "completed"
    assert demo.outcome == "selected"
    assert candidate.stage == "selected"
    assert "Clear explanation" in demo.feedback


def test_no_show_keeps_candidate_in_demo_invited(auth_client, candidate_factory):
    candidate = candidate_factory(stage="demo_invited")
    demo = Demo(
        candidate=candidate,
        scheduled_for=datetime(2030, 1, 15, 10, 30, tzinfo=UTC),
        mode="phone",
    )
    db.session.add(demo)
    db.session.commit()

    response = auth_client.post(
        f"/staff/demos/{demo.id}/outcome",
        data={
            f"outcome-{demo.id}-outcome": "no_show",
            f"outcome-{demo.id}-feedback": "Please reschedule.",
        },
    )
    assert response.status_code == 302
    assert demo.status == "no_show"
    assert candidate.stage == "demo_invited"


def test_stage_update_appends_private_timestamped_note(auth_client, candidate_factory):
    candidate = candidate_factory(notes="")
    response = auth_client.post(
        f"/staff/candidates/{candidate.id}/stage",
        data={"stage": "under_review", "note": "Qualification verified by phone."},
    )
    assert response.status_code == 302
    assert candidate.stage == "under_review"
    assert "Qualification verified by phone." in candidate.notes
    assert "UTC]" in candidate.notes


def test_candidate_search_and_stage_filter(auth_client, candidate_factory, vacancy_factory):
    vacancy = vacancy_factory(subject="Mathematics")
    candidate_factory(name="Seema Singh", vacancy=vacancy, stage="new")
    candidate_factory(name="Ravi Kumar", phone="919999911111", stage="selected")

    response = auth_client.get("/staff/candidates?q=Seema&stage=new")
    assert response.status_code == 200
    assert b"Seema Singh" in response.data
    assert b"Ravi Kumar" not in response.data


def test_settings_validate_and_normalize_whatsapp(auth_client):
    invalid = auth_client.post(
        "/staff/settings",
        data={
            "school_name": "SD Public School",
            "location": "Nakahara, Mirzapur",
            "whatsapp_number": "12345",
            "contact_email": "",
            "about": "Welcome teachers.",
        },
    )
    assert invalid.status_code == 200
    assert "10-digit" in invalid.get_data(as_text=True)
    assert get_settings().whatsapp_number == "919876543210"

    valid = auth_client.post(
        "/staff/settings",
        data={
            "school_name": "SD Public School",
            "location": "Nakahara, Mirzapur",
            "whatsapp_number": "+91 98765 43210",
            "contact_email": "SCHOOL@example.com",
            "about": "Welcome teachers.",
        },
    )
    assert valid.status_code == 302
    settings = get_settings()
    assert settings.whatsapp_number == "919876543210"
    assert settings.contact_email == "school@example.com"


def test_closed_vacancy_does_not_offer_public_sharing(auth_client, vacancy_factory):
    vacancy = vacancy_factory(status="closed")
    response = auth_client.get(f"/staff/vacancies/{vacancy.id}")
    assert response.status_code == 200
    assert b"This vacancy is not public" in response.data
    assert b"Open poster" not in response.data


def test_candidate_delete_removes_demo_history_but_keeps_vacancy(
    auth_client, candidate_factory, vacancy_factory
):
    vacancy = vacancy_factory()
    candidate = candidate_factory(vacancy=vacancy)
    demo = Demo(
        candidate=candidate,
        scheduled_for=datetime(2030, 1, 15, 5, 0, tzinfo=UTC),
        mode="in_person",
    )
    db.session.add(demo)
    db.session.commit()
    candidate_id = candidate.id
    demo_id = demo.id
    vacancy_id = vacancy.id

    assert auth_client.get(f"/staff/candidates/{candidate_id}/delete").status_code == 405
    response = auth_client.post(f"/staff/candidates/{candidate_id}/delete")

    assert response.status_code == 302
    assert db.session.get(Candidate, candidate_id) is None
    assert db.session.get(Demo, demo_id) is None
    assert db.session.get(Vacancy, vacancy_id) is not None


def test_editing_candidate_phone_recomputes_dedupe_key(auth_client, vacancy_factory):
    from school_hiring.services.applications import dedupe_key_for, submit_application

    vacancy = vacancy_factory()
    response = auth_client.post(
        "/staff/candidates/new", data=candidate_form_data(vacancy.id)
    )
    assert response.status_code == 302
    candidate = db.session.scalar(select(Candidate))

    response = auth_client.post(
        f"/staff/candidates/{candidate.id}/edit",
        data=candidate_form_data(vacancy.id, phone="9812345670"),
    )
    assert response.status_code == 302
    db.session.refresh(candidate)
    assert candidate.phone == "919812345670"
    assert candidate.dedupe_key == dedupe_key_for(
        vacancy.id, "Seema Singh", "919812345670"
    )

    # The same teacher applying online with the corrected number is a
    # duplicate, not a second record.
    existing, created = submit_application(
        vacancy=vacancy,
        name="Seema Singh",
        phone="9812345670",
        qualification="B.Ed.",
        contact_consent=True,
    )
    assert created is False
    assert existing.id == candidate.id
    assert len(db.session.scalars(select(Candidate)).all()) == 1


def test_editing_candidate_into_existing_record_is_rejected(
    auth_client, vacancy_factory
):
    vacancy = vacancy_factory()
    assert (
        auth_client.post(
            "/staff/candidates/new", data=candidate_form_data(vacancy.id)
        ).status_code
        == 302
    )
    assert (
        auth_client.post(
            "/staff/candidates/new",
            data=candidate_form_data(
                vacancy.id,
                name="Rahul Kumar",
                phone="9812345671",
                email="rahul@example.com",
            ),
        ).status_code
        == 302
    )
    rahul = db.session.scalar(select(Candidate).where(Candidate.name == "Rahul Kumar"))

    response = auth_client.post(
        f"/staff/candidates/{rahul.id}/edit",
        data=candidate_form_data(vacancy.id),  # Seema's name + phone
    )

    assert response.status_code == 200
    assert b"already exists" in response.data
    db.session.refresh(rahul)
    assert rahul.name == "Rahul Kumar"
    assert rahul.phone == "919812345671"
    assert len(db.session.scalars(select(Candidate)).all()) == 2
