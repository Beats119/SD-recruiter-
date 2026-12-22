"""Staff authentication."""

from __future__ import annotations

from urllib.parse import urlsplit

from flask import (
    Blueprint,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_user, logout_user
from sqlalchemy import select
from werkzeug.security import check_password_hash

from ..extensions import db, limiter
from ..forms import LoginForm
from ..models import StaffUser

bp = Blueprint("auth", __name__, url_prefix="/staff")

# Verified against when the email is unknown, so a login attempt takes
# comparable time whether or not the account exists.
_DUMMY_PASSWORD_HASH = (
    "scrypt:32768:8:1$2jE2IhDTmHSd7LDu$"
    "e1d79a1d731cb085afbc9d2dbdb00d5c6e751d54968a22e5a86301c3ff9b88ba87"
    "bc8ad3203423037c7d1083f4c1b9337480abda9d624ba492926ab1c11a8f2d"
)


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
@limiter.limit(
    "5 per 15 minutes",
    methods=["POST"],
    # Only failed attempts count, so staff sharing one school IP cannot
    # lock each other out by viewing the page or signing in successfully.
    deduct_when=lambda _response: bool(getattr(g, "login_failed", False)),
)
def login():
    if current_user.is_authenticated:
        return redirect(url_for("staff.dashboard"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = db.session.scalar(select(StaffUser).where(StaffUser.email == email))
        if user is None:
            check_password_hash(_DUMMY_PASSWORD_HASH, form.password.data)
            password_ok = False
        else:
            password_ok = user.check_password(form.password.data)
        if user is None or not user.active or not password_ok:
            g.login_failed = True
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
