"""Staff authentication."""

from __future__ import annotations

from urllib.parse import urlsplit

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_user, logout_user
from sqlalchemy import select

from ..extensions import db, limiter
from ..forms import LoginForm
from ..models import StaffUser

bp = Blueprint("auth", __name__, url_prefix="/staff")


def safe_staff_target(target: str | None) -> str | None:
    if not target:
        return None
    parsed = urlsplit(target)
    if parsed.scheme or parsed.netloc or not parsed.path.startswith("/staff"):
        return None
    if parsed.path.startswith("//"):
        return None
    return target


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per 15 minutes")
def login():
    if current_user.is_authenticated:
        return redirect(url_for("staff.dashboard"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = db.session.scalar(select(StaffUser).where(StaffUser.email == email))
        if user is None or not user.active or not user.check_password(form.password.data):
            flash("Email or password is incorrect.", "error")
        else:
            login_user(user, remember=False, fresh=True)
            target = safe_staff_target(request.args.get("next"))
            flash(f"Welcome, {user.name}.", "success")
            return redirect(target or url_for("staff.dashboard"))
    return render_template("auth/login.html", form=form)


@bp.post("/logout")
def logout():
    if current_user.is_authenticated:
        logout_user()
        flash("You have signed out.", "success")
    return redirect(url_for("public.index"))
