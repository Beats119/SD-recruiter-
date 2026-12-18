#!/usr/bin/env python3
"""Validate the Oracle environment without printing secret values.

This intentionally uses only the Python standard library so it can run on a
fresh Ubuntu VM before the application's virtual environment is installed.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import re
import secrets
import stat
import sys
import tempfile
from pathlib import Path

PLACEHOLDER_SECRETS = {
    "",
    "changeme",
    "development-only-change-me",
    "replace-with-a-long-random-secret",
    "secret",
}
KEY_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
LABEL_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
SECRET_LINE_PATTERN = re.compile(r"^\s*(?:export\s+)?SECRET_KEY\s*=")


def parse_env(path: Path) -> tuple[list[str], dict[str, str]]:
    """Parse the simple KEY=VALUE format used by the supplied template."""
    lines = path.read_text(encoding="utf-8").splitlines()
    values: dict[str, str] = {}
    for line_number, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[7:].lstrip()
        if "=" not in stripped:
            raise ValueError(f"line {line_number} is not a KEY=VALUE setting")
        key, value = stripped.split("=", 1)
        key = key.strip()
        if not KEY_PATTERN.fullmatch(key):
            raise ValueError(f"line {line_number} has an invalid variable name")
        if key in values:
            raise ValueError(f"duplicate variable name: {key}")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return lines, values


def validate_domain(domain: str) -> None:
    """Require a public DNS hostname, not an IP or an insecure local address."""
    if not domain:
        raise ValueError("set DOMAIN in .env to your public DNS hostname")
    if len(domain) > 253 or any(character in domain for character in ":/@"):
        raise ValueError("DOMAIN must be a bare hostname without scheme, port, or path")
    try:
        ipaddress.ip_address(domain)
    except ValueError:
        pass
    else:
        raise ValueError("DOMAIN must be a DNS hostname, not a bare IP address")

    labels = domain.split(".")
    if len(labels) < 2 or any(not LABEL_PATTERN.fullmatch(label) for label in labels):
        raise ValueError("DOMAIN contains an invalid DNS label")
    if not re.search(r"[A-Za-z]", labels[-1]) and not labels[-1].lower().startswith("xn--"):
        raise ValueError("DOMAIN must have a valid public top-level domain")

    lowered = domain.lower()
    reserved = {
        "example.com",
        "example.net",
        "example.org",
        "localhost",
        "your.public.hostname",
    }
    if lowered in reserved or any(lowered.endswith(f".{name}") for name in reserved):
        raise ValueError("replace the example DOMAIN with your own hostname")
    if lowered.endswith((".example", ".invalid", ".localhost", ".local", ".test")):
        raise ValueError("DOMAIN must be publicly resolvable, not a local/test name")


def check_permissions(path: Path) -> None:
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode != 0o600:
        raise ValueError(f"{path} must have mode 600; run chmod 600")


def atomic_write_lines(path: Path, lines: list[str]) -> None:
    """Replace an env file without exposing a partially written secret file."""
    metadata = path.stat()
    mode = stat.S_IMODE(metadata.st_mode)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent, text=True
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        # bootstrap runs as root, but the VM admin must retain ownership of
        # .env for later edits. Preserve both mode and ownership on replacement.
        os.chown(temporary, metadata.st_uid, metadata.st_gid)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def ensure_secret(path: Path, lines: list[str], values: dict[str, str], generate: bool) -> bool:
    """Generate only a missing/placeholder secret; never replace a user's key."""
    value = values.get("SECRET_KEY", "")
    if value and value not in PLACEHOLDER_SECRETS:
        if len(value) < 32:
            raise ValueError("SECRET_KEY must contain at least 32 random characters")
        return False
    if not generate:
        raise ValueError("SECRET_KEY is missing or is still a placeholder")

    generated = secrets.token_urlsafe(48)
    for index, raw in enumerate(lines):
        if SECRET_LINE_PATTERN.match(raw):
            lines[index] = f"SECRET_KEY={generated}"
            break
    else:
        lines.append(f"SECRET_KEY={generated}")
    atomic_write_lines(path, lines)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument(
        "--generate-secret",
        action="store_true",
        help="generate a secret only when the template value is missing/placeholder",
    )
    args = parser.parse_args()
    try:
        if not args.path.is_file():
            raise ValueError(f"environment file not found: {args.path}")
        check_permissions(args.path)
        lines, values = parse_env(args.path)
        validate_domain(values.get("DOMAIN", ""))
        if ensure_secret(args.path, lines, values, args.generate_secret):
            check_permissions(args.path)
            _, values = parse_env(args.path)
        if len(values.get("SECRET_KEY", "")) < 32:
            raise ValueError("SECRET_KEY must contain at least 32 random characters")
    except (OSError, ValueError) as error:
        print(f"Environment check failed: {error}", file=sys.stderr)
        return 2
    print("Environment OK; secret values were not displayed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
