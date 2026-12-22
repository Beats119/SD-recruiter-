"""Phone normalization, message construction, and manual WhatsApp deep links.

Manual links do not claim delivery or read status. Tracked school alerts use the
separate transactional outbox and official Cloud API adapter.
"""

from __future__ import annotations

import re
from urllib.parse import quote

from ..models import Candidate, Demo, SchoolSettings, Vacancy
from ..timeutils import to_school_time


def _is_indian_mobile(digits: str) -> bool:
    return len(digits) == 10 and digits[0] in "6789"


def normalize_phone(value: str | None, *, allow_blank: bool = False) -> str:
    """Return digits suitable for wa.me, including the country code.

    Teachers usually type just their 10-digit Indian mobile, so a bare
    Indian mobile (with or without the trunk 0) gets 91 added. A number
    with an explicit country code (+ or 00) is kept as entered.
    """

    raw = (value or "").strip()
    if raw and not re.fullmatch(r"[0-9+().\-\s]+", raw):
        raise ValueError("सिर्फ़ अंक लिखें, जैसे 98123 45670 · Use only digits, spaces, and + or -.")
    digits = re.sub(r"\D", "", raw)
    explicit_country_code = raw.startswith("+")
    if digits.startswith("00"):
        digits = digits[2:]
        explicit_country_code = True
    if not digits and allow_blank:
        return ""
    if explicit_country_code:
        if digits.startswith("91") and not _is_indian_mobile(digits[2:]):
            raise ValueError(
                "सही 10-digit मोबाइल नंबर लिखें। · Enter a valid 10-digit Indian mobile number after +91."
            )
        if not 8 <= len(digits) <= 15 or digits.startswith("0"):
            raise ValueError(
                "पूरा नंबर country code के साथ लिखें, जैसे +91 98123 45670 · "
                "Enter a complete phone number with country code, "
                "for example +91 98123 45670."
            )
        return digits
    if _is_indian_mobile(digits):
        return f"91{digits}"
    if digits.startswith("0") and _is_indian_mobile(digits[1:]):
        return f"91{digits[1:]}"
    if digits.startswith("91") and _is_indian_mobile(digits[2:]):
        return digits
    raise ValueError(
        "सही 10-digit मोबाइल नंबर लिखें, जैसे 98123 45670 · "
        "Enter a 10-digit Indian mobile number, "
        "or a complete number with country code such as +91 98123 45670."
    )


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
