from __future__ import annotations

import html
import re


def test_home_lists_only_open_vacancies(client, vacancy_factory):
    vacancy_factory(subject="Mathematics")
    vacancy_factory(subject="Science", status="closed")

    response = client.get("/")

    assert response.status_code == 200
    assert b"Mathematics" in response.data
    assert b"Science" not in response.data
    assert b"Teacher recruitment" in response.data
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_home_has_helpful_empty_state(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"No open vacancies right now" in response.data
    assert b"919876543210" in response.data


def test_vacancy_page_builds_reviewed_whatsapp_link(client, vacancy_factory):
    vacancy = vacancy_factory(subject="English", classes="Classes 9–10")

    response = client.get(f"/v/{vacancy.public_id}")

    assert response.status_code == 200
    assert b"Open WhatsApp application" in response.data
    assert b"does not send anything automatically" in response.data
    match = re.search(rb'href="([^"]*wa\.me[^"]*)"', response.data)
    assert match is not None
    url = html.unescape(match.group(1).decode())
    assert url.startswith("https://wa.me/919876543210?text=")
    assert "English" in url
    assert "%0A" in url


def test_closed_vacancy_is_not_public(client, vacancy_factory):
    vacancy = vacancy_factory(status="filled")
    assert client.get(f"/v/{vacancy.public_id}").status_code == 404
    assert client.get(f"/v/{vacancy.public_id}/poster").status_code == 404
    assert client.get(f"/v/{vacancy.public_id}/qr.png").status_code == 404


def test_poster_and_qr_are_shareable(client, vacancy_factory):
    vacancy = vacancy_factory()

    poster = client.get(f"/v/{vacancy.public_id}/poster")
    qr = client.get(f"/v/{vacancy.public_id}/qr.png")

    assert poster.status_code == 200
    assert b"Ready-to-forward Hindi + English message" in poster.data
    assert b"Print / save PDF" in poster.data
    assert qr.status_code == 200
    assert qr.headers["Content-Type"] == "image/png"
    assert qr.data.startswith(b"\x89PNG")


def test_missing_vacancy_uses_friendly_404(client):
    response = client.get("/v/not-a-real-vacancy")
    assert response.status_code == 404
    assert b"Vacancy not found" in response.data


def test_privacy_and_health(client):
    privacy = client.get("/privacy")
    health = client.get("/health")

    assert privacy.status_code == 200
    assert b"do not save your name" in privacy.data
    assert health.status_code == 200
    assert health.get_json() == {"status": "ok"}
