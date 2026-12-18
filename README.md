# SD Public School — WhatsApp-first teacher hiring

A mobile-friendly recruitment website for **SD Public School, Nakahara, Mirzapur**. It gives teachers a clear vacancy page and a prepared WhatsApp application, while giving authorized school staff a private register for vacancies, candidates, demos, feedback, and hiring decisions.

The application is a modular Flask monolith with SQLAlchemy. SQLite is the default; PostgreSQL can be used by changing `DATABASE_URL`.

## What the current release does

- Public, mobile-friendly vacancy pages in English and Hindi.
- Prepared `wa.me` links so a teacher reviews and sends the WhatsApp message themselves.
- Printable vacancy posters, QR codes, and ready-to-forward bilingual messages.
- Private staff login with hashed passwords, CSRF protection, login rate limiting, and secure session cookies.
- Vacancy publishing, editing, and Open / Filled / Closed status.
- Private teacher register with contact permission, source tracking, search, and filters.
- Hiring stages: New → Under review → Demo invited → Demo completed → Selected / Not selected.
- Demo scheduling in school time, outcome tracking, feedback, and private timestamped notes.
- Permanent teacher-record deletion for privacy/retention requests.
- SQLite backup command, health check, Docker deployment, and 45 automated tests.

## What it deliberately does not do yet

- It does **not** read incoming WhatsApp messages or automatically add teachers.
- It does **not** automatically send WhatsApp messages, reminders, or email.
- It does **not** claim WhatsApp delivery/read status. Staff must review and press send in WhatsApp.
- It does **not** accept CV uploads yet.
- It does **not** automatically attract teachers. The school must share the link/poster through local groups, colleges, institutes, parents, and teacher contacts.

These are separate later integrations, not hidden features of this release.

## Quick start for a developer

### 1. Install and configure

Python 3.11 or newer is recommended.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env               # Windows: copy .env.example .env
```

Edit `.env` locally. Replace `SECRET_KEY` with a long random value. A generator is:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Do not send the real secret or any staff password in chat, and never commit `.env`.

### 2. Initialize and create the first staff login

```bash
flask --app school_hiring init-db
flask --app school_hiring create-admin
```

The second command prompts for name, email, and a password with hidden input. Use at least 12 characters. The password is stored only as a secure hash.

### 3. Run locally

```bash
python run.py
```

Open `http://localhost:5000` on the developer's machine. The public page starts with no vacancies and no real WhatsApp number. Sign in at `/staff/login`, open **Settings**, and enter the school's real WhatsApp number with country code.

For an Arena/live-preview server, bind to `0.0.0.0` (already done by `run.py`) and use the provided preview URL rather than putting `localhost` in browser code.

## Daily workflow for the school

1. **Add a vacancy:** Staff dashboard → Vacancies → Add vacancy. Enter subject, classes, positions, qualification, experience, optional salary, description, and Open status.
2. **Share it:** Open the vacancy → Share → copy the public link, open the printable poster/QR code, or share the prepared Hindi + English message. Circulate it in relevant local WhatsApp/Facebook groups, nearby colleges and teacher-training institutes, and through parents and teachers.
3. **Receive interest:** A teacher opens the vacancy, taps WhatsApp, fills in their details, reviews the message, and presses send in WhatsApp.
4. **Create the private record:** Staff manually add the teacher from that conversation. Record contact permission and where they heard about the vacancy.
5. **Review and shortlist:** Update the hiring stage and add factual private notes.
6. **Arrange a demo:** Schedule the date/time on the teacher's profile. The stage becomes **Demo invited**. Use the WhatsApp button to review and send the details; scheduling alone does not notify the teacher.
7. **Record the result:** Save demo feedback and an outcome. The candidate stage updates consistently.
8. **Close the position:** Mark the vacancy Filled or Closed when appropriate. This removes its public page, poster, and QR destination.

See [`docs/SCHOOL_OWNER_GUIDE.md`](docs/SCHOOL_OWNER_GUIDE.md) for the non-technical checklist and exactly what information to provide.

## Architecture

```text
Teacher's phone                         School staff's phone/computer
   |                                             |
   v                                             v
Public vacancy/poster  ---------------->  Private staff dashboard
   |                                             |
   +---- reviewed wa.me link                     +--> Vacancy service/routes
         (no automatic send)                     +--> Candidate workflow service
                                                   +--> Demo workflow service
                              |                    |
                              +--------->  SQLAlchemy database
                                           - staff accounts
                                           - school settings
                                           - vacancies
                                           - candidates
                                           - demos
```

HTTP routes handle requests and validation. Business operations such as stage changes, demo scheduling, outcomes, phone normalization, and message construction live in `school_hiring/services/`. Models are in `school_hiring/models.py`. Demo times are stored as UTC and displayed/sent in `SCHOOL_TIMEZONE` (default `Asia/Kolkata`).

More detail: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Configuration

| Variable | Purpose | Important note |
|---|---|---|
| `SECRET_KEY` | Signs sessions and CSRF tokens | Required; at least 32 random characters in production |
| `DATABASE_URL` | Database location | Default `sqlite:///school_hiring.db`; stored under Flask's instance folder |
| `SCHOOL_WHATSAPP_NUMBER` | Optional initial school number | Can instead be entered in staff Settings; include country code |
| `SCHOOL_TIMEZONE` | Demo display/scheduling timezone | Default `Asia/Kolkata` |
| `SESSION_COOKIE_SECURE` | HTTPS-only session cookie | Set `true` behind HTTPS; local plain HTTP needs `false` |
| `TRUST_PROXY_HEADERS` | Trust one reverse proxy | Enable only behind exactly one trusted proxy |
| `RATELIMIT_STORAGE_URI` | Login rate-limit storage | `memory://` suits one process; use shared Redis for multiple workers/replicas |
| `AUTO_CREATE_DB` | Create missing tables at startup | Default true for this initial release; see upgrade caution below |
| `PORT` | Local/container port | Default `5000` |

For PostgreSQL, use a URL such as `postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME`. Keep the real URL in the hosting provider's secret settings, not in Git.

## Docker deployment

Docker Compose includes one web process and a persistent named volume for SQLite.

```bash
cp .env.example .env
# Edit .env: set a long random SECRET_KEY.
docker compose up -d --build
docker compose exec web flask --app school_hiring create-admin
```

Open port `5000`, or set `HOST_PORT` in `.env` to choose a different host port. Compose intentionally keeps the container port at `5000`.

For a local plain-HTTP test, `SESSION_COOKIE_SECURE=false` is acceptable. For a public deployment, put the app behind HTTPS and set:

```dotenv
SESSION_COOKIE_SECURE=true
TRUST_PROXY_HEADERS=true
APP_ENV=production
```

Only enable `TRUST_PROXY_HEADERS` when there is exactly one trusted reverse proxy. Use the hosting platform's persistent volume and backup facilities. Do not use an ephemeral filesystem for the database.

## Backup and restore

Local SQLite backup (the output file must not already exist):

```bash
flask --app school_hiring backup-db --output backups/school-backup.db
```

Docker SQLite backup inside the persistent volume:

```bash
docker compose exec web flask --app school_hiring backup-db --output /data/school-backup.db
```

Copy that backup to protected external storage using `docker compose cp` or the volume provider's tools. Backups contain personal teacher data and must be encrypted/access-controlled like the live database. Test restores periodically. To restore SQLite, stop the app, replace the active database with a verified backup using the volume/provider's file tools, and restart. For PostgreSQL, use `pg_dump` and the provider's restore process instead of the SQLite command.

**Upgrade caution:** this initial release uses `SQLAlchemy.create_all()` to create missing tables; it does not alter existing tables. Back up before upgrades. Add Alembic/Flask-Migrate migrations before changing models on a live database.

## Tests and quality checks

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
python -m compileall -q school_hiring tests run.py wsgi.py
```

The suite covers public/private visibility, valid and invalid login, real CSRF tokens, external-redirect rejection, vacancy publishing/closing, contact normalization and consent, candidate filtering, demo timezone conversion, stage/outcome workflows, deletion, settings, QR/poster generation, password hashing, and SQLite backups.

## Production and privacy checklist

- Keep the source repository private, especially if school-specific content is added.
- Use HTTPS, secure cookies, a persistent database, protected backups, and individual staff accounts.
- Never commit `.env`, `instance/`, SQLite files, backups, candidate exports, or credentials.
- Use shared rate-limit storage if running multiple processes or replicas.
- Collect only necessary information and record contact permission. Keep notes factual and relevant.
- Sign out on shared devices. Candidate pages are marked `Cache-Control: no-store`.
- The app sets CSP, referrer, MIME-sniffing, and permissions-policy headers. Production also denies iframe embedding; non-production live previews allow it.
- Health checks verify database connectivity without exposing connection details.

## Later phases

1. **Official WhatsApp automation:** Meta business setup, an approved provider or direct Cloud API, teacher opt-in, approved templates where required, retry/outbox handling, delivery webhooks, and current pricing review.
2. **Email:** a transactional provider, verified sender/domain, templates, bounce handling, and credentials in secret storage.
3. **CVs:** private object storage, malware/file-type checks, size limits, restricted download routes, retention/deletion, and backups.
4. **Scale/upgrades:** Alembic migrations, shared rate-limit storage, audit logs, reporting, and additional staff roles.

Do not put WhatsApp passwords, Meta tokens, email credentials, or staff passwords in source code or chat.
