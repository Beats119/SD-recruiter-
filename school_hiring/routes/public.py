"""Public vacancy, sharing, privacy, and health pages."""

from __future__ import annotations

from io import BytesIO

import qrcode
from flask import Blueprint, flash, jsonify, redirect, render_template, send_file, url_for
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db, limiter
from ..forms import ApplicationForm
from ..models import Candidate, Vacancy
from ..services.applications import submit_application
from ..services.school import get_settings
from ..services.whatsapp import (
    poster_share_message,
    vacancy_message,
    whatsapp_share_url,
    whatsapp_url,
)

bp = Blueprint("public", __name__)


@bp.get("/")
def index():
    vacancies = db.session.scalars(
        select(Vacancy)
        .where(Vacancy.status == "open")
        .order_by(Vacancy.created_at.desc())
    ).all()
    settings = get_settings()
    return render_template("public/index.html", vacancies=vacancies, settings=settings)


@bp.get("/v/<public_id>")
def vacancy(public_id: str):
    vacancy = db.session.scalar(
        select(Vacancy).where(
            Vacancy.public_id == public_id, Vacancy.status == "open"
        )
    )
    if vacancy is None:
        return render_template("error.html", code=404, message="Vacancy not found."), 404
    settings = get_settings()
    message = vacancy_message(settings, vacancy)
    apply_url = (
        whatsapp_url(settings.whatsapp_number, message)
        if settings.whatsapp_number
        else None
    )
    return render_template(
        "public/vacancy.html",
        vacancy=vacancy,
        settings=settings,
        apply_url=apply_url,
        whatsapp_message=message,
    )


@bp.route("/v/<public_id>/apply", methods=["GET", "POST"])
@limiter.limit("10 per 15 minutes", methods=["POST"])
def apply(public_id: str):
    vacancy = db.session.scalar(
        select(Vacancy).where(
            Vacancy.public_id == public_id, Vacancy.status == "open"
        )
    )
    if vacancy is None:
        return render_template("error.html", code=404, message="Vacancy not found."), 404

    settings = get_settings()
    form = ApplicationForm()
    contact_url = (
        whatsapp_url(settings.whatsapp_number, vacancy_message(settings, vacancy))
        if settings.whatsapp_number
        else None
    )
    if form.validate_on_submit():
        candidate, created = submit_application(
            vacancy=vacancy,
            name=form.name.data,
            phone=form.phone.data,
            email=form.email.data or "",
            qualification=form.qualification.data,
            experience=form.experience.data or "",
            message=form.message.data or "",
            contact_consent=form.contact_consent.data,
        )
        if created:
            flash("आवेदन मिल गया। अपना reference number संभालकर रखें। · Application received — please save your reference number.", "success")
        else:
            flash(
                "इस विवरण से आवेदन पहले से मौजूद है, इसलिए नया आवेदन नहीं बनाया गया। · An application with these details already exists, so no duplicate was created.",
                "info",
            )
        return redirect(
            url_for("public.application_confirmation", public_id=candidate.public_id)
        )

    return render_template(
        "public/apply.html",
        form=form,
        vacancy=vacancy,
        settings=settings,
        whatsapp_url=contact_url,
    )


@bp.get("/application/<public_id>/confirmation")
def application_confirmation(public_id: str):
    candidate = db.session.scalar(
        select(Candidate).where(
            Candidate.public_id == public_id, Candidate.source == "website"
        )
    )
    if candidate is None or candidate.vacancy is None:
        return render_template("error.html", code=404, message="Application not found."), 404

    settings = get_settings()
    message = (
        f"Namaste {settings.school_name}, I submitted application {candidate.reference} "
        f"for {candidate.vacancy.subject} Teacher. Please review it."
    )
    contact_url = (
        whatsapp_url(settings.whatsapp_number, message)
        if settings.whatsapp_number
        else None
    )
    return render_template(
        "public/application_confirmation.html",
        candidate=candidate,
        settings=settings,
        whatsapp_url=contact_url,
    )


@bp.get("/v/<public_id>/poster")
def poster(public_id: str):
    vacancy = db.session.scalar(
        select(Vacancy).where(
            Vacancy.public_id == public_id, Vacancy.status == "open"
        )
    )
    if vacancy is None:
        return render_template("error.html", code=404, message="Vacancy not found."), 404
    settings = get_settings()
    vacancy_url = url_for("public.vacancy", public_id=vacancy.public_id, _external=True)
    share_message = poster_share_message(settings, vacancy, vacancy_url)
    return render_template(
        "public/poster.html",
        vacancy=vacancy,
        settings=settings,
        vacancy_url=vacancy_url,
        share_message=share_message,
        share_url=whatsapp_share_url(share_message),
    )


@bp.get("/v/<public_id>/qr.png")
def vacancy_qr(public_id: str):
    vacancy = db.session.scalar(
        select(Vacancy).where(
            Vacancy.public_id == public_id, Vacancy.status == "open"
        )
    )
    if vacancy is None:
        return jsonify(error="Vacancy not found"), 404
    target = url_for("public.vacancy", public_id=vacancy.public_id, _external=True)
    image = qrcode.make(target, box_size=8, border=3)
    output = BytesIO()
    image.save(output, format="PNG")
    output.seek(0)
    response = send_file(output, mimetype="image/png", download_name="vacancy-qr.png")
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@bp.get("/privacy")
def privacy():
    return render_template("public/privacy.html", settings=get_settings())


@bp.get("/health")
def health():
    # Check database connectivity without exposing scheme, host, or candidate data.
    try:
        db.session.execute(select(1))
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(status="unavailable"), 503
    return jsonify(status="ok")
