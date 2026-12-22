from __future__ import annotations

from datetime import UTC, datetime

import pytest

from school_hiring.models import Candidate, Demo, SchoolSettings
from school_hiring.services.whatsapp import (
    candidate_message,
    normalize_phone,
    whatsapp_url,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+91 98765 43210", "919876543210"),
        ("0091 98765 43210", "919876543210"),
        ("91 98765 43210", "919876543210"),
        # Indian mobiles typed without a country code get 91 added, so
        # WhatsApp links reach the teacher instead of a wrong number.
        ("9812345670", "919812345670"),
        ("98123 45670", "919812345670"),
        ("09812345670", "919812345670"),
        # An explicit country code is honoured as-is.
        ("+1 (914) 555-2671", "19145552671"),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "12345",
        "981234567",
        "1234567890",
        "5812345670",
        "+91 1234567890",
        "91981234567",
        "1234567890123456",
        "phone: 919876543210",
    ],
)
def test_normalize_phone_rejects_invalid_numbers(raw):
    with pytest.raises(ValueError):
        normalize_phone(raw)


def test_normalize_phone_can_allow_an_unconfigured_school_number():
    assert normalize_phone("", allow_blank=True) == ""


def test_whatsapp_url_fixes_legacy_number_stored_without_country_code():
    url = whatsapp_url("9812345670", "Namaste")
    assert url.startswith("https://wa.me/919812345670?text=")


def test_whatsapp_url_encodes_message_and_uses_https():
    url = whatsapp_url("+91 98765 43210", "Namaste\nMaths & Science")
    assert url.startswith("https://wa.me/919876543210?text=")
    assert "Namaste%0AMaths%20%26%20Science" in url
    assert "+" not in url.split("?", 1)[0]


def test_candidate_message_converts_demo_time_to_school_time(app):
    settings = SchoolSettings(
        school_name="SD Public School", location="Nakahara, Mirzapur"
    )
    candidate = Candidate(name="Seema Singh")
    demo = Demo(
        scheduled_for=datetime(2030, 1, 15, 5, 0, tzinfo=UTC),
        mode="in_person",
        details="Room 2",
    )

    message = candidate_message(settings, candidate, demo)

    assert "15 Jan 2030, 10:30 AM" in message
    assert "05:00 AM" not in message
