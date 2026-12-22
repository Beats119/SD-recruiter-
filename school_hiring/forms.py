"""Validated forms for public staff workflows."""

from __future__ import annotations

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    IntegerField,
    PasswordField,
    SelectField,
    StringField,
    TextAreaField,
)
from wtforms.fields import DateTimeLocalField, EmailField
from wtforms.fields.choices import SelectChoice
from wtforms.validators import (
    DataRequired,
    Email,
    InputRequired,
    Length,
    NumberRange,
    Optional,
    ValidationError,
)

from .models import (
    CANDIDATE_SOURCES,
    CANDIDATE_STAGES,
    DEMO_MODES,
    DEMO_OUTCOMES,
    VACANCY_STATUSES,
)
from .services.whatsapp import normalize_phone

# The public form speaks Hindi first, English second — including its errors.
REQUIRED = "यह जानकारी भरें। · This field is required."
TOO_LONG = "यह बहुत लंबा है, कृपया छोटा लिखें। · This is too long; please shorten it."
BAD_EMAIL = "सही email पता लिखें, जैसे name@example.com · Enter a valid email address."


def choices(mapping: dict[str, str]) -> list[SelectChoice]:
    return [SelectChoice(value, label) for value, label in mapping.items()]


class LoginForm(FlaskForm):
    email = EmailField(
        "Email",
        validators=[DataRequired(), Email(), Length(max=255)],
        render_kw={"autocomplete": "username", "inputmode": "email"},
    )
    password = PasswordField("Password", validators=[DataRequired(), Length(max=256)], render_kw={"autocomplete": "current-password"})


class VacancyForm(FlaskForm):
    subject = StringField("Subject", validators=[DataRequired(), Length(max=160)])
    classes = StringField(
        "Classes / grades", validators=[DataRequired(), Length(max=160)]
    )
    positions = IntegerField(
        "Number of positions",
        validators=[DataRequired(), NumberRange(1, 100)],
        render_kw={"inputmode": "numeric", "min": "1", "max": "100"},
    )
    qualification = StringField(
        "Required qualification", validators=[Optional(), Length(max=255)]
    )
    experience = StringField(
        "Experience preferred", validators=[Optional(), Length(max=255)]
    )
    salary_range = StringField(
        "Salary range (optional)", validators=[Optional(), Length(max=160)]
    )
    description = TextAreaField(
        "Description and responsibilities", validators=[Optional(), Length(max=5000)]
    )
    status = SelectField(
        "Status", choices=choices(VACANCY_STATUSES), validators=[DataRequired()]
    )


class ApplicationForm(FlaskForm):
    """Public teacher application; the vacancy comes from the URL.

    Labels are Hindi first, English second: most teachers read Hindi more
    confidently, and consent must be readable to mean anything. The consent
    sentence itself is rendered in the template so the school name stays
    dynamic; this label is the fallback text.
    """

    name = StringField(
        "पूरा नाम · Full name",
        validators=[DataRequired(REQUIRED), Length(max=160, message=TOO_LONG)],
        render_kw={"autocomplete": "name"},
    )
    phone = StringField(
        "WhatsApp मोबाइल नंबर · WhatsApp mobile number",
        validators=[DataRequired(REQUIRED), Length(max=40, message=TOO_LONG)],
        render_kw={"autocomplete": "tel", "inputmode": "tel", "type": "tel"},
    )
    qualification = StringField(
        "शिक्षण योग्यता · Teaching qualification",
        validators=[DataRequired(REQUIRED), Length(max=255, message=TOO_LONG)],
    )
    experience = StringField(
        "शिक्षण अनुभव (वैकल्पिक) · Teaching experience (optional)",
        validators=[Optional(), Length(max=255, message=TOO_LONG)],
    )
    email = EmailField(
        "Email पता (वैकल्पिक) · Email address (optional)",
        validators=[Optional(), Email(BAD_EMAIL), Length(max=255, message=TOO_LONG)],
        render_kw={"autocomplete": "email", "inputmode": "email"},
    )
    message = TextAreaField(
        "संदेश (वैकल्पिक) · Message (optional)",
        validators=[Optional(), Length(max=2000, message=TOO_LONG)],
        render_kw={"rows": "4"},
    )
    contact_consent = BooleanField(
        # Short label for error summaries; the full consent sentence,
        # with the dynamic school name, is rendered in the template.
        "संपर्क की अनुमति · Contact permission",
        validators=[
            InputRequired(
                "संपर्क की अनुमति के लिए यह बॉक्स चुनें। · "
                "Please tick this box so the school may contact you."
            )
        ],
    )
    # Honeypot: people never see or complete this field; bots often do.
    website = StringField("Website", validators=[Optional(), Length(max=0)])

    def validate_phone(self, field: StringField) -> None:
        try:
            normalize_phone(field.data)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc


class CandidateForm(FlaskForm):
    vacancy = SelectField("Vacancy", validators=[Optional()])
    name = StringField("Teacher's full name", validators=[DataRequired(), Length(max=160)])
    phone = StringField(
        "WhatsApp phone number",
        validators=[DataRequired(), Length(max=40)],
        render_kw={"inputmode": "tel", "type": "tel", "autocomplete": "off"},
    )
    email = EmailField(
        "Email (optional)",
        validators=[Optional(), Email(), Length(max=255)],
        render_kw={"inputmode": "email", "autocomplete": "off"},
    )
    qualification = StringField(
        "Qualification", validators=[Optional(), Length(max=255)]
    )
    experience = StringField(
        "Experience", validators=[Optional(), Length(max=255)]
    )
    source = SelectField(
        "How did they find the school?",
        choices=choices(CANDIDATE_SOURCES),
        validators=[DataRequired()],
    )
    stage = SelectField(
        "Hiring stage", choices=choices(CANDIDATE_STAGES), validators=[DataRequired()]
    )
    contact_consent = BooleanField(
        "The teacher agrees to be contacted about this application",
        default=True,
        validators=[InputRequired()],
    )
    notes = TextAreaField(
        "Private staff notes", validators=[Optional(), Length(max=5000)]
    )

    def validate_phone(self, field: StringField) -> None:
        try:
            normalize_phone(field.data)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc


class StageForm(FlaskForm):
    stage = SelectField(
        "Update stage", choices=choices(CANDIDATE_STAGES), validators=[DataRequired()]
    )
    note = TextAreaField(
        "Add a private note (optional)", validators=[Optional(), Length(max=2000)]
    )


class DemoForm(FlaskForm):
    scheduled_for = DateTimeLocalField(
        "Demo date and time (school time)",
        validators=[DataRequired()],
        format="%Y-%m-%dT%H:%M",
    )
    mode = SelectField(
        "Mode", choices=choices(DEMO_MODES), validators=[DataRequired()]
    )
    details = StringField(
        "Venue, class, or meeting details", validators=[Optional(), Length(max=255)]
    )


class DemoOutcomeForm(FlaskForm):
    outcome = SelectField(
        "Outcome", choices=choices(DEMO_OUTCOMES), validators=[DataRequired()]
    )
    feedback = TextAreaField(
        "Demo feedback and private notes", validators=[Optional(), Length(max=5000)]
    )


class SettingsForm(FlaskForm):
    school_name = StringField(
        "School name", validators=[DataRequired(), Length(max=160)]
    )
    location = StringField(
        "Location", validators=[DataRequired(), Length(max=255)]
    )
    whatsapp_number = StringField(
        "School WhatsApp number",
        validators=[Optional(), Length(max=40)],
        render_kw={"inputmode": "tel", "type": "tel"},
    )
    contact_email = EmailField(
        "Public contact email (optional)",
        validators=[Optional(), Email(), Length(max=255)],
        render_kw={"inputmode": "email", "autocomplete": "off"},
    )
    notification_email = EmailField(
        "Application alert email (private)",
        validators=[Optional(), Email(), Length(max=255)],
        render_kw={"inputmode": "email", "autocomplete": "off"},
    )
    notification_whatsapp_number = StringField(
        "WhatsApp alert number (private)",
        validators=[Optional(), Length(max=40)],
        render_kw={"inputmode": "tel", "type": "tel"},
    )
    about = TextAreaField(
        "Short introduction", validators=[Optional(), Length(max=2000)]
    )

    def validate_whatsapp_number(self, field: StringField) -> None:
        try:
            normalize_phone(field.data, allow_blank=True)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def validate_notification_whatsapp_number(self, field: StringField) -> None:
        try:
            normalize_phone(field.data, allow_blank=True)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
