"""SD Public School teacher-hiring application factory."""

from __future__ import annotations

from pathlib import Path

from flask import Flask, render_template, request
from flask_wtf.csrf import CSRFError
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import Config
from .extensions import csrf, db, limiter, login_manager, migrate
from .models import (
    CANDIDATE_SOURCES,
    CANDIDATE_STAGES,
    DEMO_MODES,
    VACANCY_STATUSES,
    StaffUser,
    utc_now,
)
from .timeutils import to_school_time


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    if app.config["APP_ENV"] == "production" and (
        len(app.config["SECRET_KEY"]) < 32
        or app.config["SECRET_KEY"]
        in {"development-only-change-me", "replace-with-a-long-random-secret"}
    ):
        raise RuntimeError("Set a random SECRET_KEY of at least 32 characters for production.")

    if app.config.get("TRUST_PROXY_HEADERS"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db, directory=app.config["MIGRATIONS_DIR"])
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    from . import cli
    from .routes import auth, public, staff

    app.register_blueprint(public.bp)
    app.register_blueprint(auth.bp)
    app.register_blueprint(staff.bp)
    cli.register_commands(app)

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            return db.session.get(StaffUser, int(user_id))
        except (TypeError, ValueError):
            return None

    with app.app_context():
        if app.config.get("AUTO_CREATE_DB", True):
            db.create_all()
            from .services.school import get_settings

            get_settings()

    @app.context_processor
    def inject_shared_values():
        from .services.school import get_settings

        return {
            "school_settings": get_settings(),
            "current_year": utc_now().year,
            "vacancy_status_labels": VACANCY_STATUSES,
            "candidate_stage_labels": CANDIDATE_STAGES,
            "candidate_source_labels": CANDIDATE_SOURCES,
            "demo_mode_labels": DEMO_MODES,
        }

    @app.template_filter("school_datetime")
    def school_datetime(value):
        if value is None:
            return "—"
        return to_school_time(value).strftime("%d %b %Y, %I:%M %p")

    @app.template_filter("phone_display")
    def phone_display(value: str) -> str:
        return f"+{value}" if value else "—"

    @app.after_request
    def secure_response(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        csp = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self'; font-src 'self'; connect-src 'self'; "
            "object-src 'none'; base-uri 'self'; form-action 'self'"
        )
        if app.config["APP_ENV"] == "production":
            # Local/Arena previews may be iframed; deployed staff pages may not.
            response.headers.setdefault("X-Frame-Options", "DENY")
            csp += "; frame-ancestors 'none'"
        response.headers.setdefault("Content-Security-Policy", csp)
        if request.path.startswith("/staff"):
            response.headers["Cache-Control"] = "no-store"
        if request.is_secure:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    @app.errorhandler(404)
    def not_found(_error):
        return (
            render_template(
                "error.html", code=404, message="The requested page was not found."
            ),
            404,
        )

    @app.errorhandler(403)
    def forbidden(_error):
        return (
            render_template(
                "error.html", code=403, message="You do not have access to this page."
            ),
            403,
        )

    @app.errorhandler(CSRFError)
    def csrf_error(_error):
        return (
            render_template(
                "error.html",
                code=400,
                message="The form expired or was invalid. Go back, refresh, and try again.",
            ),
            400,
        )

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        return (
            render_template(
                "error.html",
                code=500,
                message="Something went wrong. Please try again; no message was sent.",
            ),
            500,
        )

    return app
