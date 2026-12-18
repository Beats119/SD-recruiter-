#!/usr/bin/env bash
# Prepare a fresh Oracle Ubuntu VM. Run from /opt/school-hiring with sudo.
# The script is intentionally idempotent and never prints environment values.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
EXPECTED_ROOT="/opt/school-hiring"

if [[ "$ROOT" != "$EXPECTED_ROOT" ]]; then
    echo "Place the project at $EXPECTED_ROOT before running this bootstrap." >&2
    echo "Current project path: $ROOT" >&2
    exit 2
fi
if (( EUID != 0 )); then
    echo "Run this script with sudo from $EXPECTED_ROOT." >&2
    exit 2
fi
if [[ ! -f /etc/os-release ]]; then
    echo "This bootstrap supports Ubuntu VMs only." >&2
    exit 2
fi
# shellcheck disable=SC1091
. /etc/os-release
if [[ "${ID:-}" != "ubuntu" ]]; then
    echo "Use the Ubuntu image specified in docs/ORACLE_CLOUD.md (found: ${ID:-unknown})." >&2
    exit 2
fi
architecture="$(dpkg --print-architecture)"
case "$architecture" in
    arm64|amd64) ;;
    *)
        echo "Unsupported VM architecture: $architecture. Use an Always Free Arm64 or AMD64 VM." >&2
        exit 2
        ;;
esac

if [[ ! -f "$ROOT/.env" ]]; then
    cat >&2 <<'EOF'
Create the private environment file as the VM user first:
  cd /opt/school-hiring
  cp deploy/oracle/env.example .env
  chmod 600 .env
  nano .env
Set DOMAIN to your public DNS hostname, save the file, then rerun this bootstrap.
The bootstrap will generate SECRET_KEY without displaying it.
EOF
    exit 2
fi
chmod 600 "$ROOT/.env"

if ! command -v python3 >/dev/null 2>&1; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y python3
fi
python3 "$ROOT/deploy/oracle/validate_env.py" "$ROOT/.env" --generate-secret

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y ca-certificates curl git python3 ufw unattended-upgrades

# Use Docker's signed apt repository, not the convenience curl|sh installer.
# Existing unofficial packages are left untouched and require deliberate review.
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
    if dpkg-query -W -f='${Status}' \
        docker.io docker-compose docker-compose-v2 podman-docker 2>/dev/null \
        | grep -q 'install ok installed'; then
        echo "Unofficial Docker packages were detected. Review/remove them using Docker's Ubuntu guide before rerunning." >&2
        exit 2
    fi
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
        -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    suite="${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}"
    if [[ -z "$suite" ]]; then
        echo "Could not determine the Ubuntu release codename." >&2
        exit 2
    fi
    cat > /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $suite
Components: stable
Architectures: $architecture
Signed-By: /etc/apt/keyrings/docker.asc
EOF
    apt-get update
    apt-get install -y \
        docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker
docker info >/dev/null

# Allow only the intended host ports. Oracle's subnet security list must also
# allow 80/443; Docker-published ports can bypass UFW, so never publish 5000.
ssh_port="$(sshd -T 2>/dev/null | awk '$1 == "port" {print $2; exit}')"
ssh_port="${ssh_port:-22}"
if [[ ! "$ssh_port" =~ ^[0-9]+$ ]]; then
    echo "Could not determine the SSH port; configure UFW manually." >&2
    exit 2
fi
ufw allow "$ssh_port/tcp" comment 'SSH administration'
ufw allow 80/tcp comment 'Caddy HTTP challenge and HTTPS redirect'
ufw allow 443/tcp comment 'Caddy HTTPS'
if ! ufw status | grep -q 'Status: active'; then
    ufw --force enable
fi

# Security updates are installed without an automatic reboot. Reboot during a
# planned maintenance window and rerun the smoke/backup checks afterwards.
cat > /etc/apt/apt.conf.d/90-school-hiring-updates <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
Unattended-Upgrade::Automatic-Reboot "false";
EOF

cd "$ROOT"
COMPOSE=(docker compose --env-file "$ROOT/.env" -f "$ROOT/compose.oracle.yaml")
if ! "${COMPOSE[@]}" up -d --build; then
    "${COMPOSE[@]}" logs --no-color --tail=120 || true
    exit 1
fi

ready=false
for _attempt in {1..36}; do
    if "${COMPOSE[@]}" exec -T web python -c \
        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=3)" \
        >/dev/null 2>&1; then
        ready=true
        break
    fi
    sleep 5
done
if [[ "$ready" != true ]]; then
    echo "The web container did not become healthy; recent logs follow." >&2
    "${COMPOSE[@]}" ps || true
    "${COMPOSE[@]}" logs --no-color --tail=120 || true
    exit 1
fi
"${COMPOSE[@]}" exec -T web flask --app school_hiring init-db

# Install the host-only backup configuration and daily timer after the app is
# healthy. The default is local, access-controlled storage; configure an
# off-VM destination before trusting this as disaster recovery.
if [[ ! -f /etc/school-hiring-backup.env ]]; then
    install -m 600 "$ROOT/deploy/oracle/backup.env.example" /etc/school-hiring-backup.env
else
    chmod 600 /etc/school-hiring-backup.env
fi
install -m 644 "$ROOT/deploy/oracle/school-hiring-backup.service" \
    /etc/systemd/system/school-hiring-backup.service
install -m 644 "$ROOT/deploy/oracle/school-hiring-backup.timer" \
    /etc/systemd/system/school-hiring-backup.timer
systemctl daemon-reload
systemctl enable --now school-hiring-backup.timer

cat <<'EOF'
Oracle application services are running and the daily backup timer is enabled.
Next steps from /opt/school-hiring:
  1. Create your first staff login (the password prompt is hidden):
     sudo docker compose --env-file .env -f compose.oracle.yaml exec web flask --app school_hiring create-admin
  2. After DNS and Caddy HTTPS work, run the read-only public checks:
     bash deploy/oracle/smoke.sh YOUR_PUBLIC_HOSTNAME
  3. Make and verify a backup:
     sudo bash deploy/oracle/backup.sh
Do not enter real teacher data until HTTPS, staff login, persistence, restore,
and notification delivery have been tested. See docs/ORACLE_CLOUD.md.
EOF
