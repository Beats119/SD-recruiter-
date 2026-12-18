from __future__ import annotations

import importlib
import os
from pathlib import Path


def test_environment_file_loader_reads_local_configuration(tmp_path, monkeypatch):
    from school_hiring import config

    monkeypatch.delenv("SMTP_HOST", raising=False)
    (tmp_path / ".env").write_text("SMTP_HOST=smtp.from-file.example\n")

    config.load_environment(tmp_path)

    assert os.environ["SMTP_HOST"] == "smtp.from-file.example"


def test_production_defaults_to_migrations_instead_of_create_all(monkeypatch):
    from school_hiring import config

    try:
        with monkeypatch.context() as patched:
            patched.setenv("APP_ENV", "production")
            patched.delenv("AUTO_CREATE_DB", raising=False)
            importlib.reload(config)
            assert config.Config.AUTO_CREATE_DB is False
    finally:
        importlib.reload(config)


def test_docker_context_excludes_real_environment_files():
    root = Path(__file__).resolve().parents[1]
    ignored = (root / ".dockerignore").read_text().splitlines()

    assert ".env" in ignored
    assert ".env.*" in ignored
    assert "!.env.example" in ignored
