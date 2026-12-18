# Technical architecture

## Design choice: modular monolith

The first release intentionally uses one deployable Flask application, one relational database, and server-rendered mobile pages. This avoids operating separate public, admin, queue, and notification services before the school has real usage. Route, service, model, and template boundaries keep later integrations replaceable.

```text
school_hiring/
├── __init__.py          Application factory, security headers, error handlers
├── config.py            Environment configuration
├── extensions.py        Shared SQLAlchemy/login/CSRF/rate-limit extensions
├── models.py            Staff, settings, vacancy, candidate, demo tables
├── forms.py             Validation and normalized form input
├── cli.py               init-db, create-admin, backup-db
├── timeutils.py         UTC <-> school-time conversion
├── routes/
│   ├── public.py        Vacancies, poster, QR, privacy, health
│   ├── auth.py          Login/logout and safe post-login redirects
│   └── staff.py         Private dashboard and hiring operations
├── services/
│   ├── candidates.py    Transactional stage/demo operations
│   ├── school.py        Singleton school settings
│   └── whatsapp.py      Phone normalization and reviewed deep links
├── templates/           Public and private Jinja pages
└── static/              Local CSS and JavaScript; no third-party frontend CDN
```

## Request flows

### Teacher discovery and application

```text
Shared link / poster QR
        ↓
GET / or GET /v/<public_id>
        ↓
Open vacancy row is read from the database
        ↓
Prepared bilingual message is constructed
        ↓
Teacher opens https://wa.me/<school-number>?text=...
        ↓
Teacher reviews and presses Send in WhatsApp
        ↓
Staff manually creates a Candidate with contact consent
```

Only `open` vacancies are publicly visible. Filled/closed vacancy pages, posters, and QR endpoints return 404. Public pages have no teacher application form and do not silently save personal data.

### Staff hiring workflow

```text
Staff login (rate-limited, CSRF-protected)
        ↓
Dashboard / vacancy / candidate register
        ↓
Candidate stage service
        ↓
Demo schedule service → candidate becomes demo_invited
        ↓
Staff reviews and sends WhatsApp deep link manually
        ↓
Demo outcome service → demo status + candidate stage + feedback
        ↓
Vacancy marked filled/closed when recruitment ends
```

`change_stage`, `schedule_demo`, and `record_demo_outcome` own their database commits. This keeps related changes in one transaction instead of relying on a template or separate staff updates. Demo outcome mapping is centralized:

| Outcome | Demo status | Candidate stage |
|---|---|---|
| completed | completed | demo_completed |
| selected | completed | selected |
| not_selected | completed | not_selected |
| no_show | no_show | demo_invited |
| cancelled | cancelled | under_review |

Staff can still correct a stage manually when needed.

## Data model

| Table | Important fields | Purpose |
|---|---|---|
| `staff_users` | name, unique email, password hash, active | Private access; plaintext passwords are never stored |
| `school_settings` | school name, location, WhatsApp number, email, about | One public identity/configuration row |
| `vacancies` | UUID public ID, subject, classes, positions, requirements, salary, description, status | Public opportunities and internal requisition |
| `candidates` | UUID, optional vacancy FK, name, normalized phone, email, qualification, experience, source, stage, consent, private notes | Private teacher hiring register |
| `demos` | candidate FK, scheduled time, mode, details, status, outcome, feedback | Demo history and decisions |

Candidate deletion cascades to demo history but leaves the vacancy intact. Public vacancy UUIDs avoid exposing sequential database IDs. Candidate records are never rendered on public pages.

## Time and messaging correctness

- Demo form values are interpreted in `SCHOOL_TIMEZONE`, converted to UTC for storage, and converted back for dashboard and WhatsApp display.
- SQLite may return naive datetimes; display helpers explicitly treat those as UTC before conversion.
- `normalize_phone` accepts common phone punctuation, handles `00` international prefixes, requires 8–15 digits and a country code, and rejects a leading zero or arbitrary letters.
- WhatsApp integration is currently a deep-link adapter. It has no delivery webhook and therefore never marks a message sent, delivered, or read.
- Scheduling a demo changes internal state only; it does not claim the teacher was notified.

## Security and privacy controls

- Flask-Login required on every `/staff` workflow; inactive accounts are rejected.
- Passwords use Werkzeug's adaptive password hashing.
- Flask-WTF CSRF checks protect all POST forms, including prefixed demo-outcome forms.
- Login throttling is five attempts per 15 minutes per remote address; production replicas need shared storage.
- Post-login redirects allow local staff paths only.
- Session cookies are HTTP-only, SameSite=Lax, and HTTPS-only when configured.
- Private responses use `Cache-Control: no-store`.
- CSP, `nosniff`, referrer policy, and permissions policy are set centrally. Production also sends `X-Frame-Options: DENY` and `frame-ancestors 'none'`; non-production live previews may be iframed.
- Contact consent is required when creating/editing a candidate.
- Candidate deletion is POST-only, CSRF-protected, and JavaScript-confirmed.
- Public privacy text accurately describes current collection and messaging behavior.
- `.env`, instance data, databases, and backups are Git-ignored.

## Persistence and deployment

SQLAlchemy allows the same models to run on SQLite or PostgreSQL. SQLite is appropriate for a single small school process with a persistent volume and regular online backups. PostgreSQL is preferable for multiple processes, larger data, or provider-managed backups.

The initial schema is created with `create_all()`. It does not migrate altered columns. A live schema change requires a backup and a proper Alembic/Flask-Migrate migration; this should be added before the next model-changing phase.

Gunicorn serves `wsgi:app`. Docker defaults to one worker with four threads, a non-root user, a persistent `/data` volume, and a database-aware `/health` endpoint. Multiple workers/replicas require a deliberate database and shared rate-limit storage decision.

## Deliberate later work

- Official WhatsApp Cloud API/provider adapter with opt-in, templates, business verification, pricing review, and compliance.
- Transactional outbox/message table, background worker, retries, idempotency, and provider webhooks before claiming automated delivery status.
- Transactional email provider and verified sender.
- Private CV object storage with restricted downloads, file validation, retention, and backup.
- Alembic migrations, audit events, staff roles, reporting, and additional outreach analytics.

These features are not represented as working in the current UI or documentation.
