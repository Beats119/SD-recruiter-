# Oracle Cloud Always Free — SD Public School deployment

## Read this first

This guide prepares **one small Oracle VM** for the complete Flask application. It is deliberately opinionated so a beginner does not have to choose between several database and server layouts.

**Current verification boundary:** the application tests and deployment/restore checks pass in the development workspace, including real temporary-database migration and damaged-backup rejection tests. Docker and Caddy are not installed in that workspace, so the supplied Compose file, bootstrap, end-to-end container restore wrapper, Caddy certificate issuance, and systemd timer have **not** been run on an Oracle VM yet. No public URL or real email/WhatsApp delivery is claimed. Complete the fake-data checks below before using real teacher information.

### The supplied layout

```text
Teacher's phone
      |
      | HTTPS (443), HTTP redirect/challenge (80)
      v
Oracle VM public IPv4
      |
      v
Caddy container ---- HTTP only inside Docker ---- Gunicorn/web container
      |                                      |
      |                                      +---- persistent /data SQLite database
      |                                      +---- persistent /app/instance
      |
      +---- persistent Caddy certificate storage

Notification worker container ----> same SQLite database
                                  ----> configured SMTP/WhatsApp provider

Daily systemd timer ----> verified SQLite backup in /var/backups/school-hiring
                         ----> optional, separately configured rclone off-VM copy
```

- **One VM, one web container, one notification worker.** Do not scale either service. The app uses in-memory login throttling and has one outbox dispatcher by design.
- **SQLite on Oracle persistent block storage** is the least-changing small-school option. It is not shared between VMs. Named Docker volumes survive container restarts, but not VM termination or deletion.
- **Caddy is the only reverse proxy.** It obtains/renews HTTPS certificates and redirects HTTP to HTTPS. Gunicorn listens only inside the Docker network; host port `5000` is not published.
- **Backups are app-consistent and integrity-checked.** The default destination is access-controlled storage on the same VM. That is not enough for disaster recovery: configure and test an off-VM copy before real data is entered.

## 1. Cost and safety rules

Oracle separates **Always Free** resources from the **US$300/30-day Free Trial**. Current OCI documentation describes up to **2 Arm OCPUs and 12 GB RAM in total** for an Always Free tenancy, plus 200 GB block storage; older pages may show different numbers. Your console's **Always Free-eligible** label and tenancy limits are authoritative. [Oracle Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)

1. Do **not** click **Upgrade** or switch to Pay As You Go.
2. Create only resources marked **Always Free-eligible**. Do not create a paid database, load balancer, larger VM, or extra VM "just to test."
3. The sign-up page normally asks for a mobile number and a credit/debit card for identity verification. A temporary authorization hold can appear. Never send card details, OTPs, or passwords to anyone in chat. [Oracle sign-up instructions](https://docs.oracle.com/en-us/iaas/Content/GSG/Tasks/signingup_topic-Sign_Up_for_Free_Oracle_Cloud_Promotion.htm)
4. Always Free capacity can be unavailable, idle VMs can be reclaimed, and Always Free-only accounts do not include normal Oracle technical support. Keep independent backups and monitor the VM.
5. Caddy/Let's Encrypt certificates are free. **A domain name is separate**: an owned domain may cost money. The optional free `sslip.io` pilot name below is a third-party service with shared availability/rate-limit risk, not a permanent school-domain guarantee.

For this project, start with **one `VM.Standard.A1.Flex` VM using 1 OCPU and 6 GB RAM**, if that Always Free option is available. It leaves part of the current free allowance unused and is a more sensible starting point than allocating everything. This is a starting recommendation, not a performance guarantee; monitor actual usage.

## 2. Create or check the VM in Oracle Console

Use your own browser and Oracle account at [https://cloud.oracle.com/](https://cloud.oracle.com/). Do not share the login with the coding agent.

1. Check the **home region** shown in the console. Always Free compute must be created in the home region, and the home region cannot be changed later. If creating a new VM, choose the nearest available Indian region offered for Always Free; Mumbai is a reasonable choice to check first. If a VM already exists, use its actual region rather than creating a second VM.
2. Open **Compute → Instances → Create instance**.
3. Set a recognizable name such as `sd-public-school`.
4. Under **Image and shape**, choose **Ubuntu 24.04 LTS** (Canonical/Ubuntu, Arm64-compatible). The bootstrap intentionally refuses non-Ubuntu images.
5. Choose **Virtual machine → Ampere → `VM.Standard.A1.Flex`**. Select **1 OCPU / 6 GB memory** if offered, and confirm the console marks the shape **Always Free-eligible**. Do not select an A2, larger, or non-eligible shape.
6. Leave the boot volume at its default size (normally 50 GB), which fits within the 200 GB Always Free block-storage allowance. Do not create extra paid volumes.
7. Under **Networking**, create or select a VCN with a **public subnet**, and choose **Assign a public IPv4 address**. The VM needs outbound internet access for packages, certificates, and notification providers.
8. Under **Add SSH keys**, generate or upload a key pair. If Oracle generates it, download the private key to your own computer and protect it. Never commit or send the private key in chat.
9. Create the instance and wait until it is **Running**. Record its public IPv4 address from the instance details page.

If Oracle reports **out of host capacity**, try another availability domain if the console offers one, or wait and retry later. Do not respond by creating a paid shape.

### Oracle network firewall

Open **Networking → Virtual cloud networks**, select the VM's VCN and public subnet, then open its **Default Security List** (or the attached network security group). Add inbound rules:

| Purpose | Source | Protocol | Destination port |
|---|---|---|---|
| SSH administration | Your own public IP with `/32` | TCP | `22` |
| Caddy HTTP challenge and redirect | `0.0.0.0/0` | TCP | `80` |
| Public HTTPS | `0.0.0.0/0` | TCP | `443` |

- Restrict SSH to your own IP where practical. If your IP changes, update the rule or use a trusted VPN; do not lock yourself out before confirming a second access method.
- Do **not** open destination port `5000`. The supplied Compose file does not publish it.
- The Compose file does not publish UDP/443, so no HTTP/3/UDP rule is needed.
- Keep outbound access available for HTTPS package/certificate/provider connections. Oracle blocks outbound TCP port 25 by default; use a verified SMTP service on port 587 rather than trying to run a public mail server.

The bootstrap also configures UFW on the VM. Docker-published ports can bypass UFW, so the Oracle security list remains essential. Only Caddy's ports 80 and 443 are published by the supplied file.

## 3. Choose the public HTTPS name

The supplied validator requires a **bare DNS hostname**, such as `school.sdpublic-school.org`; it rejects a bare IP, `localhost`, a URL with `https://`, and known example/placeholder domains. Replace every documentation placeholder with your actual hostname. The validator checks syntax and file safety, not DNS ownership or propagation; the lookup and HTTPS checks below are still required.

### Preferred: a name you control

Create an **A record** for the chosen hostname pointing to the VM's public IPv4 address. For example, if the hostname is `hire.sdpublic-school.org`, create an A record for `hire` with that IPv4 value. Do not add an AAAA record unless IPv6 is intentionally configured. Wait for DNS propagation and verify with `dig +short hire.sdpublic-school.org` or your DNS provider's lookup tool.

### Strictly zero-cost pilot: `sslip.io`

For a temporary pilot only, a public IPv4 address such as `192.0.2.10` can be represented as `192-0-2-10.sslip.io` (replace the example address with the VM's actual address). Set that hostname as `DOMAIN`. The dotted form `192.0.2.10.sslip.io` is also documented by the service.

`sslip.io` is a third-party wildcard DNS service. Certificate issuance depends on its availability and shared certificate-authority rate limits. If issuance fails, do not repeatedly retry or weaken TLS; use a name you control. Move real recruitment to a stable school-controlled name when possible. [sslip.io documentation](https://sslip.io/)

A bare Oracle IP is deliberately not accepted by the supplied configuration. Do not use HTTP or a self-signed certificate for real applications.

## 4. Put the project on the VM

The bootstrap, backup, and restore scripts intentionally use the fixed path **`/opt/school-hiring`**. Use that exact path.

The Git command below uses this edition's Oracle deployment branch. That branch must contain the pushed `compose.oracle.yaml` and `deploy/oracle/` files; a clone cannot retrieve files that exist only on another computer. If the branch is unavailable, use a newly reviewed source ZIP that contains those files instead—do not use the older Uprush pilot ZIP.

Connect from your own computer with the SSH key you downloaded (the Ubuntu image normally uses user `ubuntu`):

```bash
ssh -i /path/to/your-private-key ubuntu@YOUR_VM_PUBLIC_IP
```

On the VM, run:

```bash
sudo mkdir -p /opt/school-hiring
sudo chown "$USER":"$USER" /opt/school-hiring
git clone --branch arena/2ced3fd2-ai-vs-real-image-detection --single-branch \
  https://github.com/Beats119/ai-vs-real-image-detection.git /opt/school-hiring
cd /opt/school-hiring
cp deploy/oracle/env.example .env
chmod 600 .env
nano .env
```

If you received a deployment ZIP instead of using Git, extract it so that `compose.oracle.yaml`, `school_hiring/`, `migrations/`, and `deploy/oracle/` are directly under `/opt/school-hiring`; do not nest them inside an extra folder.

In `nano`, set:

```dotenv
DOMAIN=your.public.hostname
```

Use the bare hostname only. Leave `SECRET_KEY=replace-with-a-long-random-secret` unchanged; the bootstrap replaces that placeholder with a random value without printing it. Optionally set the school's public manual WhatsApp number. Leave SMTP and WhatsApp API values blank until the school has configured and tested those providers. Do not copy a local `.env`, local database, or backup from another computer.

Save in nano with **Ctrl+O**, **Enter**, then exit with **Ctrl+X**. Confirm the file is private:

```bash
chmod 600 .env
```

## 5. Run the automated VM setup

From `/opt/school-hiring` on the VM:

```bash
sudo bash deploy/oracle/bootstrap.sh
```

The bootstrap may take several minutes. It:

- validates the domain, file permissions, and secret without displaying secrets;
- generates a strong `SECRET_KEY` only if the template placeholder is still present;
- installs Ubuntu prerequisites and Docker from Docker's signed apt repository;
- enables Docker at boot and configures UFW for SSH, 80, and 443;
- enables security updates without an automatic reboot;
- builds and starts the web, worker, and Caddy containers with restart policies and log rotation;
- waits for the database-backed `/health` check and runs `init-db`;
- installs the daily backup timer.

It stops rather than guessing if the path, OS, domain, permissions, or existing Docker packages are unsafe. If it fails, read the displayed error and recent container logs; do not delete volumes or disable security checks.

Useful status commands are:

```bash
cd /opt/school-hiring
sudo docker compose --env-file .env -f compose.oracle.yaml ps
sudo docker compose --env-file .env -f compose.oracle.yaml logs --no-color --tail=100 web
sudo docker compose --env-file .env -f compose.oracle.yaml logs --no-color --tail=100 worker
sudo docker compose --env-file .env -f compose.oracle.yaml logs --no-color --tail=100 caddy
```

## 6. Create the first private staff login

Run this interactively from `/opt/school-hiring`:

```bash
sudo docker compose --env-file .env -f compose.oracle.yaml exec web \
  flask --app school_hiring create-admin
```

Enter the staff member's name and school-controlled email. Choose a unique password of at least 12 characters at the hidden prompt. The password is stored only as a hash. **Do not send the password or this command's secret input in chat.** Create separate accounts for additional staff using the same command.

## 7. Verify HTTPS and the application before real data

After DNS points to the VM and ports 80/443 are open in both Oracle and the VM, run:

```bash
cd /opt/school-hiring
bash deploy/oracle/smoke.sh your.public.hostname
```

The script checks `/health`, the public page, `/staff/login`, HSTS/CSP/MIME headers, and the HTTP-to-HTTPS redirect. A passing result looks like:

```text
PASS: HTTPS health, public page, staff login, security headers, and HTTP redirect.
```

Then open these addresses in a normal browser:

- `https://your.public.hostname/health` → `{"status":"ok"}`
- `https://your.public.hostname/` → public vacancy page
- `https://your.public.hostname/staff/login` → private staff login

Sign in, open **Settings**, and enter the real school identity/contact details only when ready. Add a clearly marked **test** vacancy and submit a fake application. Check the confirmation reference, private candidate record, normalized duplicate suppression, and closed-vacancy behavior. Delete the fake candidate through its private deletion control and mark the test vacancy **Closed** so it disappears from the public site. The app has no public vacancy-delete button; if no test vacancy should remain in the database, perform this workflow on a separate fresh test installation instead. Test on a low-cost phone as well as a desktop browser.

A successful smoke test does **not** prove real SMTP/WhatsApp delivery, a restore, or physical-device behavior. Those remain separate launch checks.

## 8. Backups, retention, and restore drills

Create a backup manually:

```bash
cd /opt/school-hiring
sudo bash deploy/oracle/backup.sh
```

The script uses Flask's SQLite online backup command, copies the result to the host, runs `PRAGMA integrity_check`, sets directory/file permissions to `700`/`600`, and retains 14 timestamped backups by default. It never intentionally overwrites an existing backup.

Check the timer and its logs:

```bash
systemctl list-timers school-hiring-backup.timer
sudo journalctl -u school-hiring-backup.service -n 80 --no-pager
sudo ls -l /var/backups/school-hiring
```

The supplied timer runs daily at approximately **02:00 India time** (20:30 UTC plus a randomized delay up to 15 minutes). `Persistent=true` catches a missed run after downtime. Backup settings are in root-only `/etc/school-hiring-backup.env`, not in the public repository.

### Make a no-cost off-VM copy

The default backup is on the same VM as the database. If Oracle reclaims or loses the VM, that copy can be lost too. Until automated off-VM storage is configured, a named person must regularly download backups to a protected school computer. Do not email them or upload them to chat.

First run `sudo bash deploy/oracle/backup.sh` and note the exact `Verified backup created:` filename. On the VM, substitute that filename in this command (only the filename, not the directory):

```bash
sudo cp /var/backups/school-hiring/EXACT_BACKUP_FILENAME.db /home/ubuntu/school-hiring-backup.db
sudo chown ubuntu:ubuntu /home/ubuntu/school-hiring-backup.db
chmod 600 /home/ubuntu/school-hiring-backup.db
sha256sum /home/ubuntu/school-hiring-backup.db
```

Keep the SHA-256 value. Then, from a **Linux, macOS, or WSL terminal on your own computer**, run:

```bash
umask 077
scp -i /path/to/your-private-key ubuntu@YOUR_VM_PUBLIC_IP:/home/ubuntu/school-hiring-backup.db ./school-hiring-backup.db
chmod 600 ./school-hiring-backup.db
sha256sum ./school-hiring-backup.db
```

The two SHA-256 values must match. On Windows PowerShell, the equivalent local checksum command is `Get-FileHash .\school-hiring-backup.db -Algorithm SHA256`. After a verified download, remove only the temporary home-directory copy on the VM:

```bash
rm /home/ubuntu/school-hiring-backup.db
```

Keep the downloaded backup private; it can contain teacher personal data and staff password hashes. Automated off-VM copying is **not** preconfigured. The optional `BACKUP_RCLONE_REMOTE` setting can use a separately configured private rclone destination, but provider/IAM setup and any provider costs must be reviewed first. Never put rclone credentials in Git or chat. Enabling the same-VM timer alone is not disaster recovery.

### Practice a restore with fake data first

Use the existing pilot VM while it contains **only fake data**. You do not need—and should not create—a second paid VM. If real teacher data has already been entered, do not experiment: schedule maintenance, make multiple off-VM copies, and get technical help instead.

1. Create a recognizable fake vacancy/application, then run `sudo bash deploy/oracle/backup.sh`. Copy that backup off-VM using the steps above.
2. Change the fake data after the backup—for example, add another clearly marked test vacancy—so you can tell which state was restored.
3. From `/opt/school-hiring`, run the following, replacing the example with the **exact** filename printed by the backup command:

   ```bash
   sudo bash deploy/oracle/restore.sh /var/backups/school-hiring/school-hiring-YYYYMMDDTHHMMSSZ-PID.db
   ```

   Read the warning and type `RESTORE` in capitals. Keep the SSH session open. The site will briefly return `502` while web/worker are stopped.
4. The script saves the current database as a separate `pre-restore-...db` safety copy, stages the selected backup, runs migrations and model/column/index/migration-head checks on that staged copy, and only then atomically replaces the database. It restarts web/worker and waits for health. An unknown/newer schema is rejected; do not bypass that check.
5. If preflight fails **before replacement**, the script attempts to restart the previous services. If replacement or a later check fails, it intentionally leaves web/worker stopped and prints the safety-copy path. Do not delete volumes or repeatedly retry. Recover using that printed `pre-restore-...db` only after reviewing the error.
6. After success, run `bash deploy/oracle/smoke.sh your.public.hostname`, sign in, and confirm that the fake data matches the selected backup. Check `sudo docker compose --env-file .env -f compose.oracle.yaml ps`. Copy the printed pre-restore safety copy off-VM too, and keep it until the drill is fully verified.

### Updating without losing data

1. Make and independently copy a verified backup.
2. Review the code changes and migration notes before pulling them.
3. From `/opt/school-hiring`, run `git pull --ff-only` (or replace the files from a reviewed release ZIP).
4. Run `sudo bash deploy/oracle/bootstrap.sh`. It is idempotent: it rebuilds/restarts the containers, runs migrations, and refreshes the backup service/timer without deleting volumes.
5. Run `bash deploy/oracle/smoke.sh your.public.hostname` and test staff login plus a fake application.

**Never run `docker compose down -v` or delete `school_data`, `school_instance`, `caddy_data`, or `caddy_config` during a routine update.** Those volumes hold the database and certificate state. Existing legacy databases require the reviewed baseline/migration procedure in `README.md`, not a blind stamp.

## 9. Notifications and launch approval

The worker starts automatically and retries queued notifications, but blank provider settings mean no real delivery. Configure SMTP and/or official WhatsApp Cloud API only in the private mode-`600` `.env`, then restart the affected containers:

```bash
sudo docker compose --env-file .env -f compose.oracle.yaml up -d --force-recreate web worker
```

If you change `DOMAIN`, recreate `caddy` as well (or omit the service names to recreate all three). Use one dispatcher only. Test with the school's actual recipient and a fake application before launch. Provider acceptance is not proof that a teacher received or read a message. Manual `wa.me` contact remains a fallback and is not tracked delivery.

Before sharing the public link, complete all of these:

- [ ] Only Always Free-eligible Oracle resources are in use; no Upgrade/Pay As You Go action was taken.
- [ ] SSH is restricted, ports 80/443 work, and port 5000 is not publicly open.
- [ ] The public hostname resolves correctly and the browser shows a trusted HTTPS padlock.
- [ ] The smoke script passes, including security headers and HTTP redirect.
- [ ] Individual staff accounts work; no shared/default password is used.
- [ ] A fake application, duplicate submission, and closed vacancy behave correctly on a phone.
- [ ] The VM/container restart test preserves the database and Caddy certificates.
- [ ] A verified backup has been downloaded off the VM, a fake-data restore drill passed, and the pre-restore safety copy is retained.
- [ ] Real SMTP/WhatsApp delivery is tested, or a named person accepts the manual-contact routine.
- [ ] School identity, vacancy details, privacy text, retention rules, and staff responsibilities are approved by the school.
- [ ] Someone monitors Oracle capacity/idle-reclamation notices, disk space, containers, and backup logs.

## 10. Troubleshooting

| Symptom | Safe first checks |
|---|---|
| Bootstrap stops | Read its exact error. Confirm `/opt/school-hiring`, Ubuntu, a bare public `DOMAIN`, `.env` mode `600`, and no unofficial Docker packages. |
| Web is unhealthy | Run the `web` logs command above. Check `SECRET_KEY`, migrations, and `/data` volume permissions. Do not set `AUTO_CREATE_DB=true` as a workaround. |
| Worker is not running | Check `worker` logs and confirm web is healthy. Keep exactly one worker; do not start a second dispatcher. |
| Browser times out | Check Oracle security list/NSG, UFW, and any Oracle Ubuntu iptables rules. Confirm the public IP and that only 80/443 are intended for visitors. |
| Caddy certificate error | Confirm DNS A record, public reachability of ports 80/443, and `caddy` logs. Do not use a bare IP or disable TLS. Avoid repeated attempts against shared free-DNS rate limits. |
| `502 Bad Gateway` | Check that `web` is healthy and Caddy can resolve `web:5000`; inspect both `web` and `caddy` logs. |
| Login cookie/session problem | Confirm the site is opened with the same HTTPS hostname in `DOMAIN`, and that Caddy is the only proxy. Do not enable `TRUST_PROXY_HEADERS` through multiple unchecked proxies. |
| Backup fails | Read `journalctl -u school-hiring-backup.service`; confirm web is healthy and `/var/backups/school-hiring` is available. Never delete the only good backup to make room. |
| Restore stops or reports a safety-check failure | Read the exact error and whether replacement started. Before replacement, the previous database was not replaced. After replacement, web/worker remain stopped; preserve the printed `pre-restore-...db` safety copy and get technical help rather than deleting volumes or retrying blindly. |
| Download checksum differs | Delete the untrusted local download, keep the VM backup untouched, and repeat the copy. Do not use the mismatched file for a restore. |
| Disk space is low | Check Docker logs/volumes and old backups. Log rotation is configured, but off-VM copies and retention still need monitoring. |

For Oracle's own console/network details, use the current [Oracle Always Free documentation](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) and [Caddy automatic HTTPS documentation](https://caddyserver.com/docs/automatic-https). Do not paste private keys, `.env` contents, database URLs, or candidate data into support chats or this conversation.
