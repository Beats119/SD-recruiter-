"""WSGI entry point for Gunicorn and compatible hosts."""

from school_hiring import create_app

app = create_app()
