from __future__ import annotations

import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ORACLE = ROOT / "deploy" / "oracle"
VALIDATOR = ORACLE / "validate_env.py"


def run_validator(path: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(VALIDATOR), str(path), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )


def write_env(tmp_path: Path, domain: str, secret: str = "a" * 32, mode: int = 0o600) -> Path:
    path = tmp_path / "env"
    path.write_text(f"DOMAIN={domain}\nSECRET_KEY={secret}\n", encoding="utf-8")
    path.chmod(mode)
    return path


def test_oracle_compose_exposes_only_caddy_ports():
    compose = (ROOT / "compose.oracle.yaml").read_text(encoding="utf-8")
    caddyfile = (ORACLE / "Caddyfile").read_text(encoding="utf-8")

    assert '"80:80"' in compose
    assert '"443:443"' in compose
    assert '"5000:5000"' not in compose
    assert "reverse_proxy web:5000" in caddyfile
    assert "{$DOMAIN}" in caddyfile
    assert "tls internal" not in caddyfile.lower()


def test_oracle_compose_preserves_single_process_security_defaults():
    compose = (ROOT / "compose.oracle.yaml").read_text(encoding="utf-8")

    assert 'APP_ENV: production' in compose
    assert 'AUTO_CREATE_DB: "false"' in compose
    assert 'SESSION_COOKIE_SECURE: "true"' in compose
    assert 'TRUST_PROXY_HEADERS: "true"' in compose
    assert 'WEB_CONCURRENCY: "1"' in compose
    assert "command: flask --app school_hiring run-notification-worker" in compose
    assert "condition: service_healthy" in compose
    assert "restart: unless-stopped" in compose


def test_oracle_docker_context_excludes_host_secrets_and_deploy_files():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()

    assert ".env" in ignored
    assert ".env.*" in ignored
    assert "!.env.example" in ignored
    assert "instance" in ignored
    assert "deploy" in ignored


def test_oracle_shell_scripts_have_valid_syntax():
    if shutil.which("bash") is None:
        pytest.skip("bash is not available")
    for name in ("bootstrap.sh", "backup.sh", "smoke.sh", "restore.sh"):
        result = subprocess.run(
            ["bash", "-n", str(ORACLE / name)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, f"{name}: {result.stderr}"


def test_validator_generates_secret_without_displaying_it(tmp_path):
    path = tmp_path / ".env"
    template = (ORACLE / "env.example").read_text(encoding="utf-8")
    path.write_text(
        template.replace("DOMAIN=\n", "DOMAIN=school.sdpublic-school.org\n", 1),
        encoding="utf-8",
    )
    path.chmod(0o600)

    first = run_validator(path, "--generate-secret")
    assert first.returncode == 0, first.stderr
    secret = next(
        line.split("=", 1)[1]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("SECRET_KEY=")
    )
    assert len(secret) >= 32
    assert secret != "replace-with-a-long-random-secret"
    assert secret not in first.stdout + first.stderr
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

    second = run_validator(path, "--generate-secret")
    assert second.returncode == 0, second.stderr
    assert next(
        line.split("=", 1)[1]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("SECRET_KEY=")
    ) == secret


def test_validator_preserves_an_existing_secret(tmp_path):
    path = write_env(tmp_path, "school.sdpublic-school.org", "z" * 32)

    result = run_validator(path, "--generate-secret")

    assert result.returncode == 0, result.stderr
    assert "SECRET_KEY=" + "z" * 32 in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "domain",
    [
        "",
        "127.0.0.1",
        "localhost",
        "http://school.sdpublic-school.org",
        "school.example.com",
        "your.public.hostname",
    ],
)
def test_validator_rejects_unsafe_domains(tmp_path, domain):
    path = write_env(tmp_path, domain)

    result = run_validator(path)

    assert result.returncode != 0
    assert "a" * 32 not in result.stdout + result.stderr


@pytest.mark.parametrize("mode", [0o000, 0o400, 0o640, 0o644, 0o660])
def test_validator_requires_exact_private_environment_mode(tmp_path, mode):
    path = write_env(tmp_path, "school.sdpublic-school.org", mode=mode)

    result = run_validator(path)

    assert result.returncode != 0
    assert "mode 600" in result.stderr
    assert "chmod 600" in result.stderr


def test_backup_script_verifies_integrity_and_protects_backup_files():
    script = (ORACLE / "backup.sh").read_text(encoding="utf-8")

    assert "flask --app school_hiring backup-db" in script
    assert "PRAGMA integrity_check" in script
    assert "chmod 700" in script
    assert "chmod 600" in script
    assert "BACKUP_RCLONE_REMOTE" in script
    assert "school-hiring-*.db" in script
    assert "mv -n" in script
    assert "Refusing to overwrite an existing backup" in script


def test_backup_timer_is_daily_persistent_and_host_only():
    service = (ORACLE / "school-hiring-backup.service").read_text(encoding="utf-8")
    timer = (ORACLE / "school-hiring-backup.timer").read_text(encoding="utf-8")

    assert "EnvironmentFile=-/etc/school-hiring-backup.env" in service
    assert "ExecStart=/opt/school-hiring/deploy/oracle/backup.sh" in service
    assert "OnCalendar=*-*-* 20:30:00 UTC" in timer
    assert "Persistent=true" in timer
    assert "WantedBy=timers.target" in timer


def test_smoke_script_checks_https_redirect_and_security_headers():
    script = (ORACLE / "smoke.sh").read_text(encoding="utf-8")

    assert 'BASE="https://$DOMAIN"' in script
    assert "strict-transport-security:" in script
    assert "content-security-policy:" in script
    assert 'http://$DOMAIN/health' in script
    assert "curl --insecure" not in script
    assert "curl -k" not in script


def test_bootstrap_validates_secrets_and_does_not_open_app_port():
    script = (ORACLE / "bootstrap.sh").read_text(encoding="utf-8")

    assert "validate_env.py" in script
    assert "chmod 600" in script
    assert "ufw allow 80/tcp" in script
    assert "ufw allow 443/tcp" in script
    assert "5000/tcp" not in script
    assert 'Unattended-Upgrade::Automatic-Reboot "false"' in script
    assert "curl -fsSL https://download.docker.com/linux/ubuntu/gpg" in script


def test_oracle_templates_have_blank_secrets_and_domain():
    template = (ORACLE / "env.example").read_text(encoding="utf-8")

    assert "\nDOMAIN=\n" in template
    assert "SECRET_KEY=replace-with-a-long-random-secret" in template
    assert "\nSMTP_PASSWORD=\n" in template
    assert "\nWHATSAPP_ACCESS_TOKEN=\n" in template


def test_oracle_guide_uses_the_renamed_repository_url():
    guide = (ROOT / "docs" / "ORACLE_CLOUD.md").read_text(encoding="utf-8")

    assert "https://github.com/Beats119/SD-recruiter-.git" in guide
    assert "https://github.com/Beats119/ai-vs-real-image-detection.git" not in guide
    assert "git clone --branch arena/2ced3fd2-ai-vs-real-image-detection" in guide
