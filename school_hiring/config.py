"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


def load_environment(base_dir: Path) -> None:
    """Load a local .env without overriding real environment variables."""

    load_dotenv(base_dir / ".env", override=False)


load_environment(BASE_DIR)


def env_bool(name: str, default: bool = False) -> bool:
    """Read a conventional true/false environment variable."""

    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def get_database_uri() -> str:
    """Return a SQLAlchemy URL, normalizing older Postgres URL schemes."""

    uri = os.getenv("DATABASE_URL", "sqlite:///school_hiring.db")
    if uri.startswith("postgres://"):
        return uri.replace("postgres://", "postgresql+psycopg://", 1)
    if uri.startswith("postgresql://"):
        return uri.replace("postgresql://", "postgresql+psycopg://", 1)
    return uri


class Config:
    """Default configuration; secrets must be supplied in production."""

    APP_ENV = os.getenv("APP_ENV", "development")
    MIGRATIONS_DIR = str(BASE_DIR / "migrations")
    SECRET_KEY = os.getenv("SECRET_KEY", "development-only-change-me")
    SQLALCHEMY_DATABASE_URI = get_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = env_bool(
        "SESSION_COOKIE_SECURE", default=APP_ENV == "production"
    )
    PERMANENT_SESSION_LIFETIME = timedelta(hours=10)
    PREFERRED_URL_SCHEME = "https" if SESSION_COOKIE_SECURE else "http"
    TRUST_PROXY_HEADERS = env_bool("TRUST_PROXY_HEADERS")

    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 2 * 60 * 60  # Seconds, as required by Flask-WTF/itsdangerous.
    MAX_CONTENT_LENGTH = 64 * 1024

    RATELIMIT_ENABLED = env_bool("RATELIMIT_ENABLED", default=True)
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    SCHOOL_TIMEZONE = os.getenv("SCHOOL_TIMEZONE", "Asia/Kolkata")
    SCHOOL_WHATSAPP_NUMBER = os.getenv("SCHOOL_WHATSAPP_NUMBER", "")
    SCHOOL_NOTIFICATION_EMAIL = os.getenv("SCHOOL_NOTIFICATION_EMAIL", "")
    SCHOOL_NOTIFICATION_WHATSAPP_NUMBER = os.getenv(
        "SCHOOL_NOTIFICATION_WHATSAPP_NUMBER", ""
    )

    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", "")
    SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "SD Public School")
    SMTP_USE_TLS = env_bool("SMTP_USE_TLS", default=True)
    SMTP_USE_SSL = env_bool("SMTP_USE_SSL", default=False)
    SMTP_TIMEOUT = int(os.getenv("SMTP_TIMEOUT", "15"))

    WHATSAPP_API_URL = os.getenv("WHATSAPP_API_URL", "")
    WHATSAPP_ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
    WHATSAPP_TEMPLATE_NAME = os.getenv("WHATSAPP_TEMPLATE_NAME", "")
    WHATSAPP_TEMPLATE_LANGUAGE = os.getenv("WHATSAPP_TEMPLATE_LANGUAGE", "en_US")
    WHATSAPP_TIMEOUT = int(os.getenv("WHATSAPP_TIMEOUT", "15"))
    NOTIFICATION_POLL_INTERVAL = int(os.getenv("NOTIFICATION_POLL_INTERVAL", "30"))

    AUTO_CREATE_DB = env_bool("AUTO_CREATE_DB", default=APP_ENV != "production")
