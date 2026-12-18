# SD Public School — owner setup and usage guide

## 1. What you need to provide

You do **not** need to provide your personal WhatsApp password, a Meta access token, an email password, or any staff password in chat. A technical administrator should configure those directly in the hosting environment.

| Information | Example / format | Why it is needed |
|---|---|---|
| School display details | SD Public School; Nakahara, Mirzapur, Uttar Pradesh | Public page and posters |
| School public WhatsApp number | Country code + number; for India, `91` followed by the 10-digit number | Optional manual teacher contact/fallback |
| School public email | School-controlled address | Public contact information |
| Private alert email | School-controlled inbox | Receives new-application email alerts when SMTP is configured |
| Private alert WhatsApp | School-controlled business-enabled number | Receives Cloud API alerts when Meta is configured |
| Each vacancy | Subject, classes, number of positions | Teachers need to know what is available |
| Requirements | Qualification, experience, description/responsibilities | Helps teachers self-check and helps staff shortlist |
| Optional salary range | Publish only if comfortable making it public | Shown on the vacancy and poster |
| Staff user | Name and email for each hiring manager | Private dashboard login |
| Staff password | Chosen locally during account creation; at least 12 characters | Never send it in chat |
| Hosting | HTTPS and persistent database/backup storage | Keeps the site and data online safely |
| Domain (optional) | School's own web address | Easier to share than a temporary hosting address |

Decide who checks the dashboard, email/WhatsApp alerts, and manual WhatsApp chat regularly; who approves demos; and who makes final hiring decisions.

## 2. Initial setup

1. A technical administrator installs the app, runs database setup/migration, and creates individual staff accounts.
2. Sign in at `/staff/login`.
3. Open **Settings** and enter the school name, location, introduction, public contact details, and private alert recipients.
4. Configure SMTP and/or official WhatsApp Cloud API credentials in the hosting environment if automatic school alerts are wanted. Restart the web/worker after changing environment variables.
5. Add each actual vacancy. Use **Open** only when ready to receive applications.
6. Submit a test application on a phone. Confirm the reference page and private candidate record. Check the notification center for queued/sent/failed status.
7. If automatic delivery is not configured, agree on a manual routine for checking the dashboard and contacting teachers.
8. Share the public vacancy link/poster through local teacher and parent groups, nearby colleges, teacher-training institutes, and existing school contacts.

**No real email or WhatsApp provider delivery has been verified yet.** A successful automated test uses fake providers; it is not proof that the school's accounts work.

## 3. What happens when a teacher applies

1. The teacher opens the vacancy link or scans the poster QR code.
2. The teacher fills in the direct form: name, phone/WhatsApp, optional email, qualification, experience, and message/availability.
3. The teacher gives permission for recruitment contact and submits.
4. The website saves the application and shows an `SDP-…` reference/confirmation.
5. The school can see the application privately. If configured, an email and/or WhatsApp alert is queued for delivery.
6. Repeating the same normalized name/phone for the same vacancy returns the existing application instead of creating a duplicate.

A manual **Open WhatsApp** button may also be available. Opening it does not send a message by itself, does not save an application, and is not tracked as delivery. The teacher must review and press Send in WhatsApp, and staff must handle that conversation manually.

## 4. Understanding notification status

- **Pending:** queued or waiting for its next retry.
- **Sent:** the configured provider accepted the request and returned a message ID. This does not prove delivery or reading.
- **Failed:** five delivery attempts failed. Staff can read the visible error and use **Retry** after correcting the configuration/problem.
- **No alert configured:** the application is still safely saved; use the dashboard/manual contact routine.

The system does not read incoming WhatsApp replies and does not claim read receipts. Demo scheduling also does not notify the teacher automatically; review and send any demo details separately.

## 5. Regular hiring routine

- Check new applications and the notification center daily.
- Update each teacher's stage after review.
- Record only relevant, respectful, factual private notes.
- Schedule a demo on the teacher's profile and confirm date/time/venue directly with the teacher.
- After the demo, save feedback and outcome.
- Confirm joining details directly with selected teachers.
- Mark the vacancy **Filled** or **Closed** so new applications are rejected.

## 6. Costs and accounts to expect

- The website/manual WhatsApp-link fallback needs no WhatsApp API credential, but normal internet/phone costs apply.
- Hosting, persistent storage, backups, and a custom domain may have charges.
- SMTP may require a transactional email provider account and verified sender.
- Official WhatsApp Cloud API use requires Meta business/phone/template setup, compliance with opt-in/template rules, and possible per-message charges. Confirm current Meta/provider requirements and prices before enabling it.
- CV storage or SMS features are not included in this release.

## 7. Privacy and safety rules for staff

- Use individual accounts; do not share passwords.
- Sign out on shared computers and phones.
- Collect only information needed for recruitment and record contact permission.
- Do not add scraped or purchased contact lists.
- Keep `.env`, credentials, the database, exports, and backups private and access-controlled. The application source being in a public repository does not make candidate data public; never commit real data.
- Use the teacher profile's deletion option when a record is no longer required or erasure is requested, subject to applicable record-keeping obligations.
- Do not post candidate names, phone numbers, notes, references, or demo feedback in public groups.

## 8. Launch checklist

- [ ] Real school identity, public contact details, and private recipients saved in Settings.
- [ ] At least one real vacancy entered and checked on a low-cost phone.
- [ ] Test direct application shows a reference and appears once in the private register.
- [ ] Repeat test submission does not create a duplicate.
- [ ] Closed vacancy rejects a new application.
- [ ] Poster QR code opens the correct public vacancy.
- [ ] Email/WhatsApp alerts have been tested with real provider configuration, or a manual fallback routine is assigned.
- [ ] Notification failures can be seen and retried by authorized staff.
- [ ] Staff login works and each staff member has an individual account.
- [ ] Someone is assigned to check the dashboard and contact channels daily.
- [ ] HTTPS, persistent storage, secure cookies, and protected backups are enabled.
- [ ] Existing-database migration/backfill was reviewed if upgrading an older installation.
- [ ] Vacancy links have been shared through several local channels.
