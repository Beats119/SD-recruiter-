"""WhatsApp deep-link helpers.

This module deliberately does not claim delivery or read status. Staff review and
send each message in WhatsApp. An official API adapter can be added later without
changing the database workflow.
"""

from __future__ import annotations

import re
from urllib.parse import quote

from ..models import Candidate, Demo, SchoolSettings, Vacancy
from ..timeutils import to_school_time


def normalize_phone(value: str | None, *, allow_blank: bool = False) -> str:
    """Return digits suitable for wa.me, including the country code."""

    raw = (value or "").strip()
    if raw and not re.fullmatch(r"[0-9+().\-\s]+", raw):
        raise ValueError("Use only digits, spaces, and phone punctuation such as + or -.")
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("00"):
        digits = digits[2:]
    if not digits and allow_blank:
        return ""
    if not 8 <= len(digits) <= 15:
        raise ValueError(
            "Enter a complete phone number with country code (8–15 digits)."
        )
    if digits.startswith("0"):
        raise ValueError("Include the country code and remove the leading 0.")
    return digits


def whatsapp_url(phone: str, message: str) -> str:
    number = normalize_phone(phone)
    return f"https://wa.me/{number}?text={quote(message, safe='')}"


def whatsapp_share_url(message: str) -> str:
    return f"https://wa.me/?text={quote(message, safe='')}"


def vacancy_message(settings: SchoolSettings, vacancy: Vacancy) -> str:
    return (
        f"Namaste {settings.school_name}, I am interested in the {vacancy.subject} "
        f"teacher vacancy for {vacancy.classes}.\n\n"
        "My name: \nQualification: \nExperience: \n"
        "Please share the demo and joining details.\n\n"
        f"नमस्ते {settings.school_name}, मुझे {vacancy.subject} शिक्षक "
        f"({vacancy.classes}) के पद में रुचि है।\n"
        "मेरा नाम: \nयोग्यता: \nअनुभव: \n"
        "कृपया डेमो और joining की जानकारी दें।"
    )


def candidate_message(
    settings: SchoolSettings, candidate: Candidate, demo: Demo | None = None
) -> str:
    greeting = (
        f"Namaste {candidate.name}, thank you for your interest in teaching at "
        f"{settings.school_name}, {settings.location}."
    )
    hindi_greeting = (
        f"नमस्ते {candidate.name} जी, {settings.school_name}, {settings.location} "
        "में शिक्षण के पद के लिए आपकी रुचि के लिए धन्यवाद।"
    )
    if demo is None:
        return (
            f"{greeting}\nWe have received your details and will contact you about "
            f"the next step.\n\n{hindi_greeting}\nहम आपके विवरण की समीक्षा करके "
            "अगले चरण की जानकारी देंगे।"
        )

    scheduled = to_school_time(demo.scheduled_for).strftime("%d %b %Y, %I:%M %p")
    return (
        f"{greeting}\nYour teaching demo is scheduled for {scheduled} "
        f"(school time). Mode: {demo.mode.replace('_', ' ')}. "
        f"{demo.details}\nPlease reply to confirm.\n\n"
        f"{hindi_greeting}\nआपका शिक्षण डेमो {scheduled} (school time) पर "
        "निर्धारित है। कृपया पुष्टि करने के लिए उत्तर दें।"
    )


def poster_share_message(
    settings: SchoolSettings, vacancy: Vacancy, vacancy_url: str
) -> str:
    return (
        f"Teacher vacancy at {settings.school_name}, {settings.location}\n"
        f"Subject: {vacancy.subject}\nClasses: {vacancy.classes}\n"
        f"Positions: {vacancy.positions}\n"
        f"Qualification: {vacancy.qualification}\n"
        f"Apply / details: {vacancy_url}\n\n"
        f"शिक्षक रिक्ति — {settings.school_name}, {settings.location}\n"
        f"विषय: {vacancy.subject}\nकक्षा: {vacancy.classes}\n"
        f"पद: {vacancy.positions}\nयोग्यता: {vacancy.qualification}\n"
        f"आवेदन / जानकारी: {vacancy_url}\n"
        "कृपया इस संदेश को अन्य शिक्षकों तक भी भेजें।"
    )
