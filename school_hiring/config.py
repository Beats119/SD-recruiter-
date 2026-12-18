"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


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
    AUTO_CREATE_DB = env_bool("AUTO_CREATE_DB", default=True)
