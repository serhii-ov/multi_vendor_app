# Putting the site online

For one server with Ubuntu 24.04. The commands are for its administrator (`root`), and
`app.example.com` stands for your domain. The project lives in `/srv/booking`.

## Before you start

- A server with at least 2 GB of memory, and a domain whose A record points to it
- An account for sending emails (SMTP), and one at Twilio for SMS
- The email records of your domain, see below
- The details of your company in `frontend/src/pages/legal.tsx`, committed to Git

### The email records

Without them, mail services such as Gmail put your emails into spam or refuse them. They are TXT or
CNAME records, added where you manage the domain. Your email company shows the exact values, often
under "Domain authentication" or "Verify your domain".

| Record | Usual name | What it says | Example |
|---|---|---|---|
| SPF | the domain in the sender's address | which servers may send for it | `v=spf1 include:spf.EMAIL-COMPANY ~all` |
| DKIM | `SELECTOR._domainkey.` and the domain | the key that proves an email is not forged | given by the email company |
| DMARC | `_dmarc.` and the domain | what to do with emails that fail both | `v=DMARC1; p=none; rua=mailto:YOUR-ADDRESS` |

- "The domain" is the part after the @ in `DEFAULT_FROM_EMAIL`. Some email companies use a name of
  their own for SPF, such as `send.` and the domain. Then follow their instructions.
- A name may have only **one** SPF record. If there is one already, for example for your office
  mail, add the new `include:` to it instead of creating a second.
- Start DMARC with `p=none`, which only sends reports. Change it to `p=quarantine` after some weeks,
  once the reports show that all of your own emails pass.

Changes can take up to a day or two to be visible everywhere. To look: `dig +short TXT _dmarc.YOUR-DOMAIN`
(from the package `bind9-dnsutils`).

## 1. Programs and the user

```
apt update && apt install nginx postgresql python3-venv git certbot python3-certbot-nginx rclone ufw
```

Node.js 22 or later is needed too; Ubuntu's own is older, see nodejs.org.

```
ufw allow OpenSSH && ufw allow 'Nginx Full' && ufw enable
useradd --system --create-home --home-dir /home/booking --shell /usr/sbin/nologin booking
install -d -o booking -g www-data -m 750 /srv/booking
install -d -o booking -g booking -m 700 /var/backups/booking
```

## 2. The database

```
sudo -u postgres createuser --pwprompt booking
sudo -u postgres createdb --owner booking booking
```

## 3. The project

A private repository needs a deploy key of GitHub for the user `booking`.

```
cd /srv/booking
sudo -u booking git clone REPOSITORY .
sudo -u booking python3 -m venv .multi_vendor_app
sudo -u booking .multi_vendor_app/bin/pip install -r requirements.txt
sudo -u booking cp .env.example .env && chmod 600 .env
sudo -u booking python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Write the last line into `.env` as `DJANGO_SECRET_KEY`, and fill in all the others. Then:

```
sudo -u booking .multi_vendor_app/bin/python manage.py check --deploy
sudo -u booking .multi_vendor_app/bin/python manage.py migrate
sudo -u booking .multi_vendor_app/bin/python manage.py collectstatic --noinput
sudo -u booking .multi_vendor_app/bin/python manage.py createsuperuser
cd frontend && sudo -u booking npm ci && sudo -u booking npm run build && cd ..
```

`check` names the settings that are still empty or still have the value of the example. It cannot tell
whether a password is right, so step 7 tries the emails.

## 4. HTTPS and nginx

```
certbot certonly --nginx -d app.example.com --deploy-hook "systemctl reload nginx"
sed 's/app.example.com/YOUR-DOMAIN/' deploy/nginx.conf > /etc/nginx/sites-available/booking
ln -s /etc/nginx/sites-available/booking /etc/nginx/sites-enabled/
rm /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
```

The certificate renews itself. Once HTTPS has worked for some weeks, raise 3600 to 31536000 both
in `DJANGO_HSTS_SECONDS` and in the nginx file. Browsers remember it: it cannot be taken back.

## 5. Services

```
cp deploy/booking-*.service deploy/booking-*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now booking-web booking-emails booking-daily.timer booking-backup.timer
```

| Service | What it does |
|---|---|
| `booking-web` | answers the requests |
| `booking-emails` | sends **all** emails and the reminders |
| `booking-backup` | every night: saves the database and the photos |
| `booking-daily` | every night: deletes old data, as the privacy policy promises |
| `booking-alert@` | sends an email when one of the others fails |

## 6. Backups on another computer

Without this, everything is lost if the server is. Create a storage place at another company, and
set it up with `sudo -u booking rclone config`. Put a remote of the type `crypt` in front of it, so
that the files are encrypted, and keep its two passwords somewhere other than the server. Then write
into `/etc/booking-backup.env`:

```
BACKUP_REMOTE=NAME-OF-THE-CRYPT-REMOTE:
BACKUP_DAYS=14
```

Try it: `systemctl start booking-backup && journalctl -u booking-backup -n 5`.
The number of days must be the same as `backupDays` in `legal.tsx`. Keep a copy of `.env` in a
password manager: backups do not contain it.

## 7. Hearing about problems

- `sudo -u booking .multi_vendor_app/bin/python manage.py send_alert "Hello"` must reach you.
- Then ask for a new password for an account with a Gmail address. In the email, choose "Show original":
  SPF, DKIM and DMARC must all say PASS. Sign up once with your own phone too, to try the SMS.
- A server that is off cannot send emails. Let a monitoring service, many are free for one
  address, ask `https://app.example.com/api/health/` every five minutes and email you if the
  answer is not 200. It also notices if emails have been waiting for more than ten minutes.
- Logs: `journalctl -u 'booking-*' --since today`

## 8. Updating

```
sudo /srv/booking/deploy/update.sh
```

It makes a backup first. If one of the service files has changed, repeat step 5.

## 9. Restoring a backup

Into a new database first, so that nothing is lost if the backup is the wrong one:

```
sudo -u postgres createdb --owner booking booking_restored
sudo -u booking pg_restore --no-owner --exit-on-error -h 127.0.0.1 -U booking -d booking_restored /var/backups/booking/DATE.dump
```

Then set `DB_NAME=booking_restored` in `.env` and run `systemctl restart booking-web booking-emails`.
Photos: `sudo -u booking tar -xzf /var/backups/booking/DATE.media.tar.gz -C /srv/booking`.

Accounts deleted after the backup was made are back then, so delete them again.
**Try this once before the first customers come.** A backup nobody has restored is only a hope.
