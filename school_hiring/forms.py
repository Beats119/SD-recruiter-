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


def choices(mapping: dict[str, str]) -> list[SelectChoice]:
    return [SelectChoice(value, label) for value, label in mapping.items()]


class LoginForm(FlaskForm):
    email = EmailField(
        "Email", validators=[DataRequired(), Email(), Length(max=255)]
    )
    password = PasswordField("Password", validators=[DataRequired(), Length(max=256)])


class VacancyForm(FlaskForm):
    subject = StringField("Subject", validators=[DataRequired(), Length(max=160)])
    classes = StringField(
        "Classes / grades", validators=[DataRequired(), Length(max=160)]
    )
    positions = IntegerField(
        "Number of positions", validators=[DataRequired(), NumberRange(1, 100)]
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
    """Public teacher application; the vacancy comes from the URL."""

    name = StringField("Full name", validators=[DataRequired(), Length(max=160)])
    phone = StringField(
        "WhatsApp phone number", validators=[DataRequired(), Length(max=40)]
    )
    email = EmailField(
        "Email address (optional)",
        validators=[Optional(), Email(), Length(max=255)],
    )
    qualification = StringField(
        "Teaching qualification", validators=[DataRequired(), Length(max=255)]
    )
    experience = StringField(
        "Teaching experience", validators=[Optional(), Length(max=255)]
    )
    message = TextAreaField(
        "Message or demo availability", validators=[Optional(), Length(max=2000)]
    )
    contact_consent = BooleanField(
        "I agree that SD Public School may contact me about this application.",
        validators=[InputRequired()],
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
        "WhatsApp phone number", validators=[DataRequired(), Length(max=40)]
    )
    email = EmailField("Email (optional)", validators=[Optional(), Email(), Length(max=255)])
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
        "School WhatsApp number", validators=[Optional(), Length(max=40)]
    )
    contact_email = EmailField(
        "Public contact email (optional)",
        validators=[Optional(), Email(), Length(max=255)],
    )
    notification_email = EmailField(
        "Application alert email (private)",
        validators=[Optional(), Email(), Length(max=255)],
    )
    notification_whatsapp_number = StringField(
        "WhatsApp alert number (private)",
        validators=[Optional(), Length(max=40)],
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
