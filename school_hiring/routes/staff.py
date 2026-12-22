"""Private staff dashboard and hiring workflows."""

from __future__ import annotations

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import login_required
from sqlalchemy import func, or_, select
from wtforms.fields.choices import SelectChoice

from ..extensions import db
from ..forms import (
    CandidateForm,
    DemoForm,
    DemoOutcomeForm,
    SettingsForm,
    StageForm,
    VacancyForm,
)
from ..models import (
    CANDIDATE_SOURCES,
    CANDIDATE_STAGES,
    VACANCY_STATUSES,
    Candidate,
    Demo,
    Notification,
    Vacancy,
    utc_now,
)
from ..services.applications import dedupe_key_for, find_by_dedupe_key
from ..services.candidates import change_stage, record_demo_outcome, schedule_demo
from ..services.notifications import KIND_LABELS, notification_kind
from ..services.school import get_settings
from ..services.whatsapp import (
    candidate_message,
    normalize_phone,
    poster_share_message,
    vacancy_message,
    whatsapp_share_url,
    whatsapp_url,
)
from ..timeutils import local_to_utc

bp = Blueprint("staff", __name__, url_prefix="/staff")


def vacancy_or_404(vacancy_id: int) -> Vacancy:
    vacancy = db.session.get(Vacancy, vacancy_id)
    if vacancy is None:
        abort(404)
    return vacancy


def candidate_or_404(candidate_id: int) -> Candidate:
    candidate = db.session.get(Candidate, candidate_id)
    if candidate is None:
        abort(404)
    return candidate


def set_vacancy_choices(form: CandidateForm) -> None:
    vacancies = db.session.scalars(select(Vacancy).order_by(Vacancy.subject)).all()
    form.vacancy.choices = [SelectChoice("", "General application / not specified")] + [
        SelectChoice(str(vacancy.id), f"{vacancy.subject} — {vacancy.classes}")
        for vacancy in vacancies
    ]


def flash_form_errors(form) -> None:
    for field_name, errors in form.errors.items():
        for error in errors:
            label = getattr(form, field_name).label.text
            flash(f"{label}: {error}", "error")


@bp.get("")
@login_required
def dashboard():
    open_vacancies = db.session.scalar(
        select(func.count(Vacancy.id)).where(Vacancy.status == "open")
    ) or 0
    total_candidates = db.session.scalar(select(func.count(Candidate.id))) or 0
    new_candidates = db.session.scalar(
        select(func.count(Candidate.id)).where(Candidate.stage == "new")
    ) or 0
    upcoming_demo_count = db.session.scalar(
        select(func.count(Demo.id)).where(
            Demo.status == "scheduled", Demo.scheduled_for >= utc_now()
        )
    ) or 0
    selected_count = db.session.scalar(
        select(func.count(Candidate.id)).where(Candidate.stage == "selected")
    ) or 0

    recent_candidates = db.session.scalars(
        select(Candidate).order_by(Candidate.created_at.desc()).limit(6)
    ).all()
    upcoming_demos = db.session.scalars(
        select(Demo)
        .where(Demo.status == "scheduled", Demo.scheduled_for >= utc_now())
        .order_by(Demo.scheduled_for.asc())
        .limit(5)
    ).all()
    stage_rows = db.session.execute(
        select(Candidate.stage, func.count(Candidate.id)).group_by(Candidate.stage)
    ).all()
    stage_counts = {stage: count for stage, count in stage_rows}

    return render_template(
        "staff/dashboard.html",
        open_vacancies=open_vacancies,
        total_candidates=total_candidates,
        new_candidates=new_candidates,
        upcoming_demo_count=upcoming_demo_count,
        selected_count=selected_count,
        recent_candidates=recent_candidates,
        upcoming_demos=upcoming_demos,
        stage_counts=stage_counts,
        stages=CANDIDATE_STAGES,
    )


@bp.get("/vacancies")
@login_required
def vacancies():
    status = request.args.get("status", "").strip()
    query = select(Vacancy).order_by(Vacancy.created_at.desc())
    if status in VACANCY_STATUSES:
        query = query.where(Vacancy.status == status)
    items = db.session.scalars(query).all()
    return render_template(
        "staff/vacancies.html",
        vacancies=items,
        statuses=VACANCY_STATUSES,
        selected_status=status,
    )


def populate_vacancy(vacancy: Vacancy, form: VacancyForm) -> None:
    vacancy.subject = form.subject.data.strip()
    vacancy.classes = form.classes.data.strip()
    vacancy.positions = form.positions.data
    vacancy.qualification = (form.qualification.data or "").strip()
    vacancy.experience = (form.experience.data or "").strip()
    vacancy.salary_range = (form.salary_range.data or "").strip()
    vacancy.description = (form.description.data or "").strip()
    vacancy.status = form.status.data
    vacancy.updated_at = utc_now()


@bp.route("/vacancies/new", methods=["GET", "POST"])
@login_required
def vacancy_new():
    form = VacancyForm()
    if form.validate_on_submit():
        vacancy = Vacancy()
        populate_vacancy(vacancy, form)
        db.session.add(vacancy)
        db.session.commit()
        flash("Vacancy published. You can now share its link or poster.", "success")
        return redirect(url_for("staff.vacancy_detail", vacancy_id=vacancy.id))
    if request.method == "GET":
        form.positions.data = 1
        form.status.data = "open"
    return render_template("staff/vacancy_form.html", form=form, vacancy=None)


@bp.get("/vacancies/<int:vacancy_id>")
@login_required
def vacancy_detail(vacancy_id: int):
    vacancy = vacancy_or_404(vacancy_id)
    settings = get_settings()
    vacancy_url = url_for("public.vacancy", public_id=vacancy.public_id, _external=True)
    share_message = poster_share_message(settings, vacancy, vacancy_url)
    apply_url = (
        whatsapp_url(settings.whatsapp_number, vacancy_message(settings, vacancy))
        if settings.whatsapp_number
        else None
    )
    candidates = sorted(
        vacancy.candidates, key=lambda candidate: candidate.created_at, reverse=True
    )
    return render_template(
        "staff/vacancy_detail.html",
        vacancy=vacancy,
        candidates=candidates,
        settings=settings,
        vacancy_url=vacancy_url,
        share_message=share_message,
        share_url=whatsapp_share_url(share_message),
        apply_url=apply_url,
    )


@bp.route("/vacancies/<int:vacancy_id>/edit", methods=["GET", "POST"])
@login_required
def vacancy_edit(vacancy_id: int):
    vacancy = vacancy_or_404(vacancy_id)
    form = VacancyForm(obj=vacancy)
    if form.validate_on_submit():
        populate_vacancy(vacancy, form)
        db.session.commit()
        flash("Vacancy updated.", "success")
        return redirect(url_for("staff.vacancy_detail", vacancy_id=vacancy.id))
    return render_template("staff/vacancy_form.html", form=form, vacancy=vacancy)


@bp.get("/candidates")
@login_required
def candidates():
    query_text = request.args.get("q", "").strip()[:100]
    stage = request.args.get("stage", "").strip()
    vacancy_id = request.args.get("vacancy", type=int)

    query = select(Candidate).order_by(Candidate.created_at.desc())
    if query_text:
        pattern = f"%{query_text}%"
        query = query.where(
            or_(
                Candidate.name.ilike(pattern),
                Candidate.phone.ilike(pattern),
                Candidate.qualification.ilike(pattern),
            )
        )
    if stage in CANDIDATE_STAGES:
        query = query.where(Candidate.stage == stage)
    if vacancy_id:
        query = query.where(Candidate.vacancy_id == vacancy_id)

    items = db.session.scalars(query).all()
    all_vacancies = db.session.scalars(select(Vacancy).order_by(Vacancy.subject)).all()
    return render_template(
        "staff/candidates.html",
        candidates=items,
        stages=CANDIDATE_STAGES,
        sources=CANDIDATE_SOURCES,
        vacancies=all_vacancies,
        query_text=query_text,
        selected_stage=stage,
        selected_vacancy=vacancy_id,
    )


def populate_candidate(candidate: Candidate, form: CandidateForm) -> None:
    candidate.vacancy_id = int(form.vacancy.data) if form.vacancy.data else None
    candidate.name = " ".join(form.name.data.split())
    candidate.phone = normalize_phone(form.phone.data)
    # Keep the dedupe key in step with the identity fields so a later
    # online application from the same teacher is recognised as a duplicate.
    candidate.dedupe_key = (
        dedupe_key_for(candidate.vacancy_id, candidate.name, candidate.phone)
        if candidate.vacancy_id
        else None
    )
    candidate.email = (form.email.data or "").strip().lower()
    candidate.qualification = (form.qualification.data or "").strip()
    candidate.experience = (form.experience.data or "").strip()
    candidate.source = form.source.data
    candidate.stage = form.stage.data
    candidate.contact_consent = form.contact_consent.data
    candidate.notes = (form.notes.data or "").strip()
    candidate.updated_at = utc_now()


def dedupe_conflict(candidate: Candidate) -> bool:
    """True when another record already holds this candidate's dedupe key."""

    if not candidate.dedupe_key:
        return False
    # The candidate may already carry the conflicting key in-session; do not
    # let the lookup flush it into the unique constraint before we can
    # report the conflict cleanly.
    with db.session.no_autoflush:
        existing = find_by_dedupe_key(candidate.dedupe_key)
    return existing is not None and existing.id != candidate.id


DUPLICATE_CANDIDATE_MESSAGE = (
    "A teacher record already exists for this name, phone number and "
    "vacancy. Open that record instead of creating a duplicate."
)


@bp.route("/candidates/new", methods=["GET", "POST"])
@login_required
def candidate_new():
    form = CandidateForm()
    set_vacancy_choices(form)
    if form.validate_on_submit():
        candidate = Candidate()
        populate_candidate(candidate, form)
        if dedupe_conflict(candidate):
            db.session.rollback()
            flash(DUPLICATE_CANDIDATE_MESSAGE, "error")
            return render_template(
                "staff/candidate_form.html", form=form, candidate=None
            )
        db.session.add(candidate)
        db.session.commit()
        flash("Teacher added to the hiring register.", "success")
        return redirect(url_for("staff.candidate_detail", candidate_id=candidate.id))
    if request.method == "GET":
        form.source.data = "whatsapp"
        form.stage.data = "new"
        form.contact_consent.data = True
        vacancy_id = request.args.get("vacancy", type=int)
        if vacancy_id and db.session.get(Vacancy, vacancy_id):
            form.vacancy.data = str(vacancy_id)
    return render_template("staff/candidate_form.html", form=form, candidate=None)


def render_candidate_detail(
    candidate: Candidate,
    *,
    stage_form: StageForm | None = None,
    demo_form: DemoForm | None = None,
    outcome_overrides: dict[int, DemoOutcomeForm] | None = None,
    status: int = 200,
):
    if stage_form is None:
        stage_form = StageForm()
        stage_form.stage.data = candidate.stage
    if demo_form is None:
        demo_form = DemoForm()
        demo_form.mode.data = "in_person"
    outcome_overrides = outcome_overrides or {}
    demo_forms = []
    for demo in candidate.demos:
        form = outcome_overrides.get(demo.id)
        if form is None:
            form = DemoOutcomeForm(prefix=f"outcome-{demo.id}")
            if demo.outcome:
                form.outcome.data = demo.outcome
            form.feedback.data = demo.feedback
        demo_forms.append((demo, form))

    settings = get_settings()
    latest_demo = candidate.demos[0] if candidate.demos else None
    greeting_url = (
        whatsapp_url(candidate.phone, candidate_message(settings, candidate))
        if candidate.contact_consent
        else None
    )
    demo_url = (
        whatsapp_url(candidate.phone, candidate_message(settings, candidate, latest_demo))
        if candidate.contact_consent and latest_demo
        else None
    )
    return (
        render_template(
            "staff/candidate_detail.html",
            candidate=candidate,
            settings=settings,
            stage_form=stage_form,
            demo_form=demo_form,
            demo_forms=demo_forms,
            stages=CANDIDATE_STAGES,
            sources=CANDIDATE_SOURCES,
            greeting_url=greeting_url,
            demo_url=demo_url,
        ),
        status,
    )


@bp.get("/candidates/<int:candidate_id>")
@login_required
def candidate_detail(candidate_id: int):
    return render_candidate_detail(candidate_or_404(candidate_id))


@bp.route("/candidates/<int:candidate_id>/edit", methods=["GET", "POST"])
@login_required
def candidate_edit(candidate_id: int):
    candidate = candidate_or_404(candidate_id)
    form = CandidateForm(obj=candidate)
    set_vacancy_choices(form)
    if form.validate_on_submit():
        populate_candidate(candidate, form)
        if dedupe_conflict(candidate):
            db.session.rollback()
            flash(DUPLICATE_CANDIDATE_MESSAGE, "error")
            return render_template(
                "staff/candidate_form.html", form=form, candidate=candidate
            )
        db.session.commit()
        flash("Teacher details updated.", "success")
        return redirect(url_for("staff.candidate_detail", candidate_id=candidate.id))
    if request.method == "GET":
        form.vacancy.data = str(candidate.vacancy_id) if candidate.vacancy_id else ""
        form.phone.data = candidate.phone
    return render_template(
        "staff/candidate_form.html", form=form, candidate=candidate
    )


@bp.post("/candidates/<int:candidate_id>/delete")
@login_required
def candidate_delete(candidate_id: int):
    candidate = candidate_or_404(candidate_id)
    name = candidate.name
    db.session.delete(candidate)
    db.session.commit()
    flash(f"{name}’s teacher record and demo history were permanently deleted.", "success")
    return redirect(url_for("staff.candidates"))


@bp.post("/candidates/<int:candidate_id>/stage")
@login_required
def candidate_stage(candidate_id: int):
    candidate = candidate_or_404(candidate_id)
    form = StageForm()
    if not form.validate_on_submit():
        flash_form_errors(form)
        return render_candidate_detail(candidate, stage_form=form, status=400)
    change_stage(candidate, form.stage.data, form.note.data or "")
    flash("Hiring stage updated.", "success")
    return redirect(url_for("staff.candidate_detail", candidate_id=candidate.id))


@bp.post("/candidates/<int:candidate_id>/demos")
@login_required
def candidate_demo_new(candidate_id: int):
    candidate = candidate_or_404(candidate_id)
    form = DemoForm()
    if not form.validate_on_submit():
        flash_form_errors(form)
        return render_candidate_detail(candidate, demo_form=form, status=400)
    demo = schedule_demo(
        candidate,
        local_to_utc(form.scheduled_for.data),
        form.mode.data,
        form.details.data or "",
    )
    flash("Demo scheduled. Send the details to the teacher on WhatsApp.", "success")
    return redirect(
        url_for("staff.candidate_detail", candidate_id=candidate.id) + f"#demo-{demo.id}"
    )


@bp.post("/demos/<int:demo_id>/outcome")
@login_required
def demo_outcome(demo_id: int):
    demo = db.session.get(Demo, demo_id)
    if demo is None:
        abort(404)
    form = DemoOutcomeForm(prefix=f"outcome-{demo.id}")
    if not form.validate_on_submit():
        flash_form_errors(form)
        return render_candidate_detail(
            demo.candidate,
            outcome_overrides={demo.id: form},
            status=400,
        )
    record_demo_outcome(demo, form.outcome.data, form.feedback.data or "")
    flash("Demo outcome and candidate stage updated.", "success")
    return redirect(
        url_for("staff.candidate_detail", candidate_id=demo.candidate_id)
        + f"#demo-{demo.id}"
    )


@bp.get("/notifications")
@login_required
def notifications():
    selected_status = request.args.get("status", "").strip()
    query = select(Notification).order_by(Notification.created_at.desc()).limit(100)
    if selected_status in {"pending", "sent", "failed"}:
        query = (
            select(Notification)
            .where(Notification.status == selected_status)
            .order_by(Notification.created_at.desc())
            .limit(100)
        )
    items = db.session.scalars(query).all()
    return render_template(
        "staff/notifications.html",
        notifications=items,
        selected_status=selected_status,
        kind_labels=KIND_LABELS,
        notification_kind=notification_kind,
    )


@bp.post("/notifications/<int:notification_id>/retry")
@login_required
def notification_retry(notification_id: int):
    notification = db.session.get(Notification, notification_id)
    if notification is None:
        abort(404)
    if notification.status != "failed":
        flash("Only a failed message can be tried again.", "error")
        return redirect(url_for("staff.notifications"))
    notification.status = "pending"
    notification.attempts = 0
    notification.last_error = ""
    notification.provider_message_id = ""
    notification.sent_at = None
    notification.next_attempt_at = utc_now()
    notification.updated_at = utc_now()
    db.session.commit()
    flash("Message queued again. It will be sent on the next delivery run.", "success")
    return redirect(url_for("staff.notifications"))


@bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    school = get_settings()
    form = SettingsForm(obj=school)
    if form.validate_on_submit():
        school.school_name = form.school_name.data.strip()
        school.location = form.location.data.strip()
        school.whatsapp_number = normalize_phone(
            form.whatsapp_number.data, allow_blank=True
        )
        school.contact_email = (form.contact_email.data or "").strip().lower()
        school.notification_email = (form.notification_email.data or "").strip().lower()
        school.notification_whatsapp_number = normalize_phone(
            form.notification_whatsapp_number.data, allow_blank=True
        )
        school.about = (form.about.data or "").strip()
        school.updated_at = utc_now()
        db.session.commit()
        flash("School settings saved.", "success")
        return redirect(url_for("staff.settings"))
    return render_template("staff/settings.html", form=form, settings=school)
