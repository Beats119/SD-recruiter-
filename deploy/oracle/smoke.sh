#!/usr/bin/env bash
# Public read-only checks. Run after DNS and Caddy HTTPS are working.
set -euo pipefail

DOMAIN="${1:-${DOMAIN:-}}"
if [[ -z "$DOMAIN" ]]; then
    echo "Usage: bash deploy/oracle/smoke.sh your.public.hostname" >&2
    exit 2
fi
if [[ "$DOMAIN" == *"://"* || "$DOMAIN" == *"/"* || "$DOMAIN" == *":"* ]]; then
    echo "Pass a bare DNS hostname, without https://, a path, or a port." >&2
    exit 2
fi

BASE="https://$DOMAIN"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

printf 'Checking HTTPS health at %s\n' "$BASE"
curl --fail --silent --show-error --max-time 30 \
    --dump-header "$WORK/health-headers" --output "$WORK/health.json" \
    "$BASE/health"
python3 - "$WORK/health.json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    payload = json.load(handle)
if payload.get("status") != "ok":
    raise SystemExit(f"Unexpected health response: {payload!r}")
PY

curl --fail --silent --show-error --max-time 30 \
    --dump-header "$WORK/index-headers" --output "$WORK/index.html" "$BASE/"
curl --fail --silent --show-error --max-time 30 \
    --output "$WORK/login.html" "$BASE/staff/login"

python3 - "$WORK/health-headers" "$WORK/index-headers" <<'PY'
import sys

for filename in sys.argv[1:]:
    with open(filename, encoding="iso-8859-1") as handle:
        headers = handle.read().lower()
    required = {
        "strict-transport-security:": "HSTS (HTTPS security header)",
        "x-content-type-options:": "MIME-sniffing protection",
        "content-security-policy:": "content security policy",
    }
    for marker, description in required.items():
        if marker not in headers:
            raise SystemExit(f"Missing {description} in {filename}")
PY

redirect_code="$(curl --silent --show-error --max-time 15 \
    --output /dev/null --write-out '%{http_code}' "http://$DOMAIN/health")"
case "$redirect_code" in
    301|302|303|307|308) ;;
    *)
        echo "Expected HTTP to redirect to HTTPS; got HTTP $redirect_code." >&2
        exit 1
        ;;
esac

printf 'PASS: HTTPS health, public page, staff login, security headers, and HTTP redirect.\n'
printf 'This does not test staff credentials, real email/WhatsApp delivery, or a restore.\n'
