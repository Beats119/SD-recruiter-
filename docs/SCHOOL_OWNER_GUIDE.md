# SD Public School — owner setup and usage guide

## 1. What you need to provide

You do **not** need to provide your personal WhatsApp password, a Meta token, or any staff password in chat.

| Information | Example / format | Why it is needed |
|---|---|---|
| School WhatsApp number | Country code + number; for India, `91` followed by the 10-digit number | Teachers use this for applications and the school uses it for demo messages |
| School display details | SD Public School; Nakahara, Mirzapur, Uttar Pradesh | Public page and posters |
| Each vacancy | Subject, classes, number of positions | Teachers need to know what is available |
| Requirements | Qualification, experience, description/responsibilities | Helps teachers self-check and helps staff shortlist |
| Optional salary range | Publish only if the school is comfortable making it public | Shown on the vacancy and poster |
| Staff user | Name and email for each person who will manage hiring | Private dashboard login |
| Staff password | Chosen locally when the account is created; at least 12 characters | Do not send it in chat or email it insecurely |
| Hosting | An account/support for HTTPS and persistent storage | Keeps the site and database online safely |
| Domain (optional) | For example, the school's own web address | Easier to share than a temporary hosting address |

For every vacancy, also decide who will check WhatsApp and the dashboard regularly, who can approve a demo, and who makes the final hiring decision.

## 2. What the school must do after installation

1. Sign in to `/staff/login` with the created staff account.
2. Open **Settings** and enter the school name, location, introduction, and WhatsApp number.
3. Add each actual vacancy. Use **Open** only when the school is ready to receive applications.
4. Open the vacancy and test the public page and prepared WhatsApp message.
5. Share the link/poster in local teacher and parent WhatsApp groups, Facebook/community groups, nearby colleges, teacher-training institutes, and through existing school contacts.
6. Ask recipients to forward the vacancy to suitable teachers.

## 3. What happens when a teacher applies

1. The teacher opens the school's vacancy link or scans the poster QR code.
2. The teacher taps **Apply on WhatsApp**.
3. WhatsApp opens with a prepared Hindi + English message.
4. The teacher adds their name, qualification, experience, and availability.
5. The teacher reviews and presses **Send** in WhatsApp.
6. The school reads the message and manually adds the teacher to the private register.

**Important:** tapping the website button does not send anything by itself. The website also does not read the teacher's reply or automatically create the candidate record.

## 4. Regular hiring routine

- Check new teachers and update their stage after review.
- Record only relevant, respectful, factual notes.
- Schedule a demo on the teacher's profile.
- Open the prepared WhatsApp demo message, check the date/time/venue, and press send yourself.
- After the demo, save feedback and the outcome.
- Confirm joining details directly with selected teachers.
- Mark the vacancy **Filled** or **Closed** so teachers do not apply for an unavailable position.

## 5. Costs and accounts to expect

- The current WhatsApp-link version needs no WhatsApp API credentials and no per-message API fee.
- Normal phone/WhatsApp usage and internet costs still apply.
- Public hosting may have a hosting charge; a custom domain may have a separate annual charge.
- Backups and persistent storage must be included in the hosting plan.
- Later automatic WhatsApp/email, CV storage, or SMS features may require provider accounts, verification, and usage fees. Confirm current provider and Meta requirements before enabling them.

## 6. Privacy and safety rules for staff

- Use individual accounts; do not share one password among several people.
- Sign out on shared computers and phones.
- Collect only information needed for recruitment and record the teacher's contact permission.
- Do not add scraped/purchased contact lists.
- Keep the repository, `.env`, database, and backups private.
- Use the teacher profile's deletion option when a record is no longer required or erasure is requested, subject to any record-keeping obligations the school has.
- Do not post candidate names, phone numbers, notes, or demo feedback in public groups.

## 7. Simple launch checklist

- [ ] Real school WhatsApp number saved in Settings.
- [ ] At least one real vacancy entered and checked on a phone.
- [ ] Prepared message opens the correct school WhatsApp chat.
- [ ] Poster QR code opens the same public vacancy.
- [ ] Staff login works and a second staff member has their own account if needed.
- [ ] Someone is assigned to check WhatsApp and the register daily.
- [ ] HTTPS and persistent storage are enabled on public hosting.
- [ ] A backup has been created and its storage location is protected.
- [ ] Vacancy link has been shared through several local channels.
