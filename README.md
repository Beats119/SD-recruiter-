# SD Public School — teacher recruitment

A mobile-friendly, bilingual teacher-recruitment application for **SD Public School, Nakahara, Mirzapur**. Teachers can discover vacancies and submit a direct application from a low-cost phone. Authorized school staff privately manage shortlisting, demos, feedback, and hiring decisions.

The application is a modular Flask monolith with SQLAlchemy. SQLite is the local/test default; PostgreSQL is supported through `DATABASE_URL`.

## Current release

- English/Hindi public vacancy pages, direct application form, printable posters, QR codes, and ready-to-forward messages.
- Database-backed applications with consent, normalized contact details, an `SDP-…` reference, confirmation page, and repeat-submission protection.
- Private staff login and vacancy/candidate/demo/feedback/hiring workflows.
- A transactional notification outbox for school email and/or official WhatsApp Cloud API alerts. Provider failure does not roll back or lose the application.
- Private recipient settings, candidate delivery history, a notification center, and manual retry of failed alerts.
- Manual `wa.me` sharing/contact remains available as a fallback. Manual actions are **not** tracked delivery.
- Database migrations, health check, SQLite backup command, Docker/Oracle VM deployment scaffolding, and automated tests.

### Delivery status—important

SMTP and WhatsApp Cloud API adapters, bounded retries, backoff, provider message IDs, and error reporting are implemented and fake-tested. **No real provider delivery has been configured or verified yet.** Real delivery requires provider accounts, sender/recipient setup, WhatsApp business/template approval and consent, and secure credentials.

Provider acceptance means the provider accepted a message; it does not prove delivery or that anyone read it. The application does not claim WhatsApp read receipts or read incoming replies.

## Developer quick start

Python 3.11 or newer is recommended.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env               # Windows: copy .env.example .env
```

Edit `.env` locally and replace `SECRET_KEY` with a long random value:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Never commit `.env` or send real secrets/passwords in chat. Real environment variables take precedence over `.env`.

Initialize the database and create the first staff account:

```bash
flask --app school_hiring init-db
flask --app school_hiring create-admin
```

`create-admin` prompts for hidden password input and requires 12–256 characters. Passwords are stored only as hashes.

Run the website:

```bash
python run.py
```

Open `http://localhost:5000` on the developer's machine and sign in at `/staff/login`. In **Settings**, enter the real school identity, public contact details, and private school notification recipients. Add real vacancies before sharing links.

For a live preview, the server binds to `0.0.0.0`; use the provided preview URL rather than embedding `localhost` in browser code.

## School workflow

1. **Add a vacancy:** Staff dashboard → Vacancies → Add vacancy. Enter subject, classes, positions, requirements, optional salary, description, and Open status.
2. **Share it:** Copy the public link, print/share the poster and QR code, or use the prepared bilingual message. Circulate through relevant local groups, colleges, institutes, parents, and teacher contacts.
3. **Teacher applies:** The teacher completes the direct form and gives contact consent. The application is saved and a reference/confirmation is shown. Repeating the same normalized application returns the existing reference rather than creating another record.
4. **School receives alerts:** If configured, queued email/WhatsApp alerts are dispatched by the worker. Otherwise, staff use the notification history and manual WhatsApp contact as fallback.
5. **Review and shortlist:** Check the private candidate register, update hiring stages, and add factual private notes.
6. **Arrange and record a demo:** Schedule in school time; save feedback and outcome afterward. Scheduling alone does not notify the teacher.
7. **Close the position:** Mark the vacancy Filled or Closed when appropriate. Closed vacancies reject new submissions.

See [`docs/SCHOOL_OWNER_GUIDE.md`](docs/SCHOOL_OWNER_GUIDE.md) for the non-technical checklist.

## Notifications

### Recipients

Set either or both private recipients in **Staff → Settings**:

- `SCHOOL_NOTIFICATION_EMAIL` / settings email for SMTP school alerts.
- `SCHOOL_NOTIFICATION_WHATSAPP_NUMBER` / settings WhatsApp number for Cloud API school alerts.

These are school recipients, not public contact details. Candidate contact consent permits recruitment communication; it does not by itself satisfy every provider's marketing/template rules.

### Email adapter

Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS` or `SMTP_USE_SSL`, and `SMTP_FROM_EMAIL`/`SMTP_FROM_NAME`. Use an app-specific password or provider secret, never a committed password. Verify the sender with the provider and test using the school's actual recipient.

### Official WhatsApp Cloud API adapter

Set `WHATSAPP_API_URL` to the full Graph API messages URL for your chosen API version and phone number ID, plus `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_TEMPLATE_NAME`, and optionally `WHATSAPP_TEMPLATE_LANGUAGE`. The adapter sends an approved template with teacher name, position, candidate reference, and private staff review URL parameters. The school must complete Meta business verification, configure the phone number, approve the template, follow opt-in/template rules, and confirm current pricing. Do not put the access token in Git or chat.

### Worker

The website saves an application and its outbox rows in one transaction. A separate worker only delivers due rows:

```bash
# One batch
flask --app school_hiring process-notifications --limit 20

# Continuous worker; Ctrl+C stops cleanly
flask --app school_hiring run-notification-worker

# Override poll seconds or process one batch and exit
flask --app school_hiring run-notification-worker --poll-interval 30
flask --app school_hiring run-notification-worker --once
```

`NOTIFICATION_POLL_INTERVAL` sets the default interval. Run only one dispatcher per installation unless the storage/concurrency design is extended with claim locking.

Each row allows five attempts with bounded exponential backoff. The fifth failure is marked `failed`; staff can inspect the visible error and retry it from the notification center. Each notification commits independently so one provider failure does not block unrelated alerts. Outbox idempotency keys prevent duplicate enqueueing for the same application/channel.

## Configuration

| Variable | Purpose | Important note |
|---|---|---|
| `SECRET_KEY` | Signs sessions and CSRF tokens | Required; at least 32 random characters in production |
| `DATABASE_URL` | Database location | Default SQLite under Flask's instance folder |
| `APP_ENV` | `development`, `testing`, or `production` | Production validates secrets and enables stricter framing |
| `AUTO_CREATE_DB` | Use model `create_all()` during setup | Defaults to true outside production and false in production; use false + migrations for deployable/existing databases |
| `SCHOOL_WHATSAPP_NUMBER` | Initial public school contact number | Can instead be entered in Settings; include country code |
| `SCHOOL_NOTIFICATION_EMAIL` | Initial private email-alert recipient | Override in private Settings |
| `SCHOOL_NOTIFICATION_WHATSAPP_NUMBER` | Initial private WhatsApp-alert recipient | Override in private Settings |
| `SCHOOL_TIMEZONE` | Demo display/scheduling timezone | Default `Asia/Kolkata` |
| `NOTIFICATION_POLL_INTERVAL` | Worker default poll seconds | Default `30` |
| `SESSION_COOKIE_SECURE` | HTTPS-only session cookie | `true` on public HTTPS; local HTTP needs `false` |
| `TRUST_PROXY_HEADERS` | Trust one reverse proxy | Enable only behind exactly one trusted proxy |
| `RATELIMIT_STORAGE_URI` | Login rate-limit storage | Use shared Redis storage for multiple processes/replicas |
| `PORT` | Local/container port | Default `5000` |

Provider variables are listed in `.env.example`. PostgreSQL example:

```text
postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME
```

Keep the real URL in hosting secret settings.

## Database setup and upgrades

For a new production database:

```dotenv
AUTO_CREATE_DB=false
```

```bash
flask --app school_hiring db upgrade
flask --app school_hiring init-db   # runs migrations and ensures default settings
```

`AUTO_CREATE_DB=true` calls `create_all()` for local/test convenience; it does not alter existing tables and does not maintain `alembic_version`. Do not use it as an upgrade mechanism.

The migration chain starts with `0001_legacy_baseline` (the original committed prototype) and continues with `0002_application_outbox` (direct applications, dedupe keys, recipient settings, and notifications). Fresh databases run both. Metadata-comparison tests verify that the migrated schema matches the models.

**Existing databases need explicit adoption; do not stamp an unknown schema.** For a database verified to match commit `1cf344d` exactly, stop writers, make a protected backup, then run:

```bash
flask --app school_hiring db stamp 0001_legacy_baseline
flask --app school_hiring db upgrade
flask --app school_hiring init-db
```

The upgrade preflights legacy website-application keys before DDL and backfills deterministic keys only for `source='website'` rows with a vacancy. Manual staff contacts keep a null key, matching current behavior. Normalized duplicate website rows or invalid legacy phone values stop the upgrade for manual review; the migration does not delete or merge personal records. Other historical schemas need a separately reviewed delta migration. See `docs/ARCHITECTURE.md`.

## Docker deployment

Compose defines web and notification-worker services sharing a persistent SQLite volume:

```bash
cp .env.example .env
# Set a long random SECRET_KEY and AUTO_CREATE_DB=false for a managed schema.
docker compose up -d --build
docker compose exec web flask --app school_hiring init-db
docker compose exec web flask --app school_hiring create-admin
```

The web container runs `init-db` before Gunicorn; with `AUTO_CREATE_DB=false`, this applies migrations and ensures default settings. The worker waits for the web health check before starting. For an existing database, back up and complete the reviewed migration/backfill procedure before starting the new containers.

Open port `5000`, or set `HOST_PORT`. For public HTTPS use `SESSION_COOKIE_SECURE=true`, `TRUST_PROXY_HEADERS=true` only with one trusted proxy, and `APP_ENV=production`.

Docker is not installed in the current development sandbox, so Compose/container startup has **not** been runtime-verified here.

## Oracle Cloud Always Free

For a single Oracle Ubuntu VM, use [`docs/ORACLE_CLOUD.md`](docs/ORACLE_CLOUD.md). The supplied `compose.oracle.yaml` adds Caddy HTTPS, keeps port 5000 private, starts one web process and one notification worker, persists the SQLite database and Caddy certificates, rotates logs, and installs a daily integrity-checked backup timer. `deploy/oracle/bootstrap.sh` automates the VM setup after the private `.env` is prepared; `deploy/oracle/smoke.sh` checks the public HTTPS deployment. `deploy/oracle/restore.sh` provides a confirmed, safety-copy-preserving restore with staged migration/schema checks.

The Oracle guide includes the exact Always Free VM/firewall/DNS choices, staff-account creation, no-cost off-VM backup downloads, a fake-data restore drill, update commands, and troubleshooting. It is a **deployment preparation**, not a claim that your VM is already live: Docker/Caddy, the end-to-end container restore wrapper, and Oracle-specific startup still require an on-VM rehearsal, and real provider delivery remains unverified.

For multiple web replicas or workers, use PostgreSQL, shared rate-limit storage, and a deliberate outbox claiming design; the current small-school setup is one web process plus one notification worker.

## Backup and restore

```bash
flask --app school_hiring backup-db --output backups/school-backup.db
# Docker SQLite:
docker compose exec web flask --app school_hiring backup-db --output /data/school-backup.db
```

The output must not already exist. Copy backups to protected external storage; they contain personal teacher data. Test restores periodically. Stop the app before replacing a SQLite database with a verified backup; on the Oracle VM, use the guarded `deploy/oracle/restore.sh` procedure in the Oracle guide rather than manually overwriting the live file. For PostgreSQL use `pg_dump` and the provider's restore process.

## Tests and quality checks

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
python -m compileall -q school_hiring tests migrations run.py wsgi.py deploy/oracle
```

Tests cover public/private visibility, authentication and CSRF, vacancy/application workflows, normalized duplicate detection and database uniqueness, a forced two-thread SQLite submission race, consent/privacy, demos, recipient settings, atomic outbox enqueueing and rollback, fake SMTP/WhatsApp adapters, retries, notification management/CLI, backups, security headers, dotenv loading, production defaults, fresh/legacy migrations, deterministic backfill, and duplicate-collision refusal.

`tests/test_route_coverage.py` adds a dummy-data matrix for all **26 current application route rules** (excluding static files), anonymous-access checks for every staff route/method, authenticated page and edit coverage, missing-record and invalid-form cases, confirmation privacy, safe health failure, honeypot/request-size limits, inactive users, and real login/application rate-limit checks. An inventory guard fails when a future route is added without updating the reviewed matrix. This is route-level automation—not exhaustive input fuzzing, a penetration test, manual browser certification, or real-provider verification.

## Production and privacy checklist

- Use HTTPS, secure cookies, a persistent database, protected backups, and individual staff accounts.
- Never commit `.env`, `instance/`, databases, backups, exports, access tokens, or provider passwords.
- Use shared rate-limit storage for multiple processes/replicas.
- Collect only necessary information and record contact permission. Keep notes factual and relevant.
- Candidate pages are private and `Cache-Control: no-store`.
- The app sets CSP, referrer, MIME-sniffing, and permissions-policy headers. Production denies iframe embedding; non-production previews may allow it.
- Health checks verify database connectivity without exposing connection details.
- Review provider opt-in/template rules and data-processing terms before enabling real delivery.

## Deliberate later work

1. Provider delivery/read webhooks if genuinely required, with authenticity verification and reconciliation.
2. Candidate acknowledgement/reminder templates and additional staff roles/audit events.
3. CV uploads in private object storage with malware/file checks, restricted downloads, retention, and backups.
4. Multi-dispatcher outbox claim locking and reporting/analytics if scale requires them.

The application does not automatically attract teachers; the school must share its vacancy links and posters.
