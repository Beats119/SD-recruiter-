# Technical architecture

## Design choice: modular monolith

The application uses one Flask codebase, one relational database, server-rendered mobile pages, and an optional notification worker. This avoids operating separate public, admin, queue, and notification services before the school has real usage. Route, service, model, integration, and template boundaries keep providers replaceable.

```text
school_hiring/
├── __init__.py          Application factory, security headers, error handlers
├── config.py            dotenv/environment configuration
├── extensions.py        SQLAlchemy, migrations, login, CSRF, rate limiting
├── models.py            Staff, settings, vacancy, candidate, demo, outbox tables
├── forms.py             Validation and normalized form input
├── cli.py               setup, staff, backup, and notification-worker commands
├── timeutils.py         UTC <-> school-time conversion
├── routes/
│   ├── public.py        Vacancies, direct application, confirmation, poster/QR
│   ├── auth.py          Login/logout and safe post-login redirects
│   └── staff.py         Private hiring and notification-management operations
├── services/
│   ├── applications.py  Validation, dedupe key, application + outbox transaction
│   ├── candidates.py    Transactional stage/demo operations
│   ├── notifications.py Idempotent enqueue, dispatch, retry and status updates
│   ├── school.py        Singleton school/public/private recipient settings
│   └── whatsapp.py      Phone normalization and reviewed manual deep links
├── integrations/
│   ├── smtp_email.py    SMTP adapter
│   └── whatsapp_cloud.py Official WhatsApp Cloud API template adapter
├── templates/           Public and private Jinja pages
└── static/              Local CSS and JavaScript; no third-party frontend CDN
```

## Request flows

### Teacher discovery and direct application

```text
Shared link / poster QR
        ↓
GET / or GET /v/<public_id>
        ↓
Open vacancy row is read from the database
        ↓
Teacher completes direct form and gives contact consent
        ↓
POST /v/<public_id>/apply → validate and normalize
        ↓
Calculate deterministic dedupe key; find existing application
        ↓
Insert Candidate + public ID + school outbox rows in ONE transaction
        ↓
Commit application before any external provider call
        ↓
Redirect to private-reference confirmation page
```

Only `open` vacancies accept applications. Filled/closed vacancy application endpoints return 404 and the service also rejects closed vacancies. Direct form submission is primary. A reviewed `wa.me` link remains a secondary/manual action and does not create or track an application.

The dedupe key is SHA-256 over `vacancy_id`, whitespace-collapsed/case-folded name, and normalized phone. Candidate `dedupe_key` has a unique index. The service checks it before insertion and recovers from a unique-constraint race by rolling back and returning the existing candidate without enqueueing another alert. Tests cover deterministic normalization and uniqueness. A two-thread SQLite test forces both requests to complete their initial lookup before either inserts, then verifies one creator, one returned existing reference, one candidate, and one alert; this exercises the unique-constraint recovery path. PostgreSQL concurrency remains environment-specific verification work.

### Notification dispatch

```text
Application transaction commits Candidate + Notification(pending)
        ↓
Worker selects due pending rows with attempts < 5
        ↓
Select configured SMTP or WhatsApp Cloud API adapter
        ↓
Provider call happens OUTSIDE the application transaction
        ↓
Commit each notification independently: sent + provider ID, or error + backoff
        ↓
Fifth failure → failed; staff may inspect/retry from notification center
```

Outbox idempotency keys use `application:{candidate.public_id}:school-{channel}` for school alerts, `application:{candidate.public_id}:applicant-ack-email` for the applicant acknowledgement, and `demo:{demo_id}:applicant-invite-email:{time}:{mode}` for demo invites, so rescheduling sends an updated invite while duplicate submissions and unrelated edits send nothing. Notification `payload.kind` (`school_alert`, `application_ack`, `demo_invite`) distinguishes rows in staff history without a schema change; applicant emails carry a `reply_to` payload when the school contact email is set. Provider adapters raise a common delivery error; unexpected adapter errors are contained per notification. `dispatch_pending(limit=20)` performs bounded work. No provider acceptance is represented as proof of reading.

### Staff hiring workflow

```text
Staff login (rate-limited, CSRF-protected)
        ↓
Dashboard / vacancy / candidate register / notification center
        ↓
Candidate stage service
        ↓
Demo schedule service → candidate becomes demo_invited
        ↓
Staff may review/send a manual WhatsApp demo message
        ↓
Demo outcome service → demo status + candidate stage + feedback
        ↓
Vacancy marked filled/closed when recruitment ends
```

`change_stage`, `schedule_demo`, and `record_demo_outcome` own their database commits. Demo outcome mapping is centralized:

| Outcome | Demo status | Candidate stage |
|---|---|---|
| completed | completed | demo_completed |
| selected | completed | selected |
| not_selected | completed | not_selected |
| no_show | no_show | demo_invited |
| cancelled | cancelled | under_review |

## Data model

| Table | Important fields | Purpose |
|---|---|---|
| `staff_users` | name, unique email, password hash, active | Private access; plaintext passwords are never stored |
| `school_settings` | public identity/contact + private notification recipients | Singleton school configuration |
| `vacancies` | UUID public ID, subject, classes, positions, requirements, salary, description, status | Public opportunities and internal requisition |
| `candidates` | UUID, nullable unique dedupe key, vacancy FK, normalized contact, consent, application message, stage, private notes | Private teacher applications/hiring register |
| `demos` | candidate FK, scheduled time, mode, details, status, outcome, feedback | Demo history and decisions |
| `notifications` | candidate FK, channel, recipient, payload, status, unique idempotency key, attempts, error, provider ID, next attempt, sent time | Transactional outbox and visible delivery history |

Candidate deletion cascades to demo and notification history but leaves the vacancy intact. Public vacancy UUIDs avoid exposing sequential database IDs. Candidate records and private recipients are never rendered on public pages. Manual `wa.me` actions are not outbox rows.

## Time and messaging correctness

- Demo form values are interpreted in `SCHOOL_TIMEZONE`, converted to UTC for storage, and converted back for display.
- SQLite may return naive datetimes; helpers explicitly treat stored values as UTC before conversion. Retry scheduling uses UTC consistently.
- `normalize_phone` accepts common punctuation and `+`/`00` international prefixes, adds `91` to a bare 10-digit Indian mobile (with or without the trunk `0`), and rejects numbers that are not a valid Indian mobile or a complete international number.
- Application phone/name normalization feeds both stored data and the deterministic dedupe key.
- Manual WhatsApp links have no delivery webhook and never mark a message sent, delivered, or read.
- Scheduling a demo changes internal state only; it does not claim the teacher was notified.

## Security and privacy controls

- Flask-Login protects every `/staff` workflow; inactive accounts are rejected.
- Passwords use Werkzeug's adaptive password hashing.
- Flask-WTF CSRF checks protect POST forms.
- Login throttling is five attempts per 15 minutes per remote address; replicas need shared storage.
- Post-login redirects allow local staff paths only.
- Session cookies are HTTP-only, SameSite=Lax, and HTTPS-only when configured.
- Private responses use `Cache-Control: no-store`.
- CSP, `nosniff`, referrer policy, and permissions policy are set centrally. Production also denies iframe embedding; non-production previews may allow it.
- Contact consent is required for direct applications and staff-created/edited candidates.
- Candidate deletion is POST-only, CSRF-protected, and JavaScript-confirmed.
- Public privacy text describes direct collection, school alerts, and manual contact accurately.
- `.env`, instance data, databases, and backups are Git-ignored.
- Provider credentials are read only from environment configuration and are never logged as part of delivery errors.

## Persistence, migrations, and deployment

SQLAlchemy supports SQLite and PostgreSQL. SQLite suits a single small school process with a persistent volume and regular online backups. PostgreSQL is preferable for multiple processes, larger data, or managed backups.

Flask-Migrate/Alembic owns deployable schema changes. A fresh-database test runs `upgrade()` and inspects actual columns/indexes; another verifies `init-db` with `AUTO_CREATE_DB=false`. `create_all()` remains only an explicit local/test convenience and does not migrate existing tables.

### Existing pre-migration database upgrade

The migration chain contains `0001_legacy_baseline`, representing commit `1cf344d`, followed by `0002_application_outbox`. A database verified to match that original schema can be adopted without recreating its tables:

1. Stop writers and create a verified backup. Inspect actual tables/columns/indexes and `alembic_version`; never stamp an unknown or partially upgraded schema.
2. Run `flask --app school_hiring db stamp 0001_legacy_baseline` only when the schema matches the original commit exactly.
3. Run `flask --app school_hiring db upgrade`, then `flask --app school_hiring init-db` to ensure singleton settings.
4. Run the test suite and a staging submission/notification smoke test before reopening writers.

Before any DDL, the second revision computes deterministic keys for legacy `source='website'` candidates with a vacancy, using the same vacancy ID, whitespace/case-normalized name, and normalized phone formula as `services.applications.dedupe_key_for`. Manual staff contacts retain null keys. Invalid phone values or normalized duplicate website keys raise a review error before schema changes; the migration never deletes or merges personal records. Other historical schemas require a separately reviewed delta migration.

Tests cover a raw legacy-schema upgrade, preservation of settings/data, website-only backfill, metadata equality with current models, and collision refusal with both rows and the baseline version intact. The generated `instance/preview.db` is local data, not a migration fixture; it is Git-ignored and must not be overwritten without a backup. Production data requires the same deliberate procedure.

Gunicorn serves `wsgi:app`. Docker Compose scaffolding defines one web and one worker with a persistent `/data` volume and a database-aware `/health` endpoint. Container startup has not been runtime-verified in the current sandbox. Multiple dispatchers require claim locking; multiple web replicas also require shared rate-limit storage and a deliberate PostgreSQL deployment.

The Oracle-specific composition adds one Caddy proxy, private container networking, persistent certificate/data volumes, log rotation, and a host backup timer. Its shell syntax, environment validator, and security invariants are automated in `tests/test_oracle_deployment.py`. `tests/test_oracle_restore.py` exercises atomic replacement and corrupt/unknown-backup refusal on temporary databases; `tests/test_oracle_restore_preflight.py` runs real application migrations and verifies wrong-path, missing-column, and missing-index refusal. These checks do not prove Docker/Caddy startup, certificate issuance, Oracle firewall behavior, the end-to-end container restore wrapper, or backup restoration on a real VM. See `docs/ORACLE_CLOUD.md` for the required fake-data rehearsal.

## Verification boundaries

Automated tests use fake provider adapters and temporary databases. They do not prove real SMTP delivery, Meta approval/credentials, provider webhooks, continuous-worker operation under a process manager, Docker startup, PostgreSQL behavior, or browser behavior across physical low-cost devices. Those require environment-specific smoke tests and monitoring before launch.
