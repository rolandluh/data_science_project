# Login server: setup

Start it on your computer (PowerShell, in the project folder):

```powershell
cd server
npm install
npm start
```

Open http://localhost:3000/. Accounts with email and password and the guest button work at once. The four services
below are optional and free to start with. Put their keys into `server/.env` (copy `server/.env.example`; Git ignores it) and
start the server again. On the hosted server the same names go into `/opt/ev-charging/.env`, then `docker compose up -d`.

## Google login

1. Open https://console.cloud.google.com, create a project, then a client ID of the type "Web application".
2. Authorised redirect address: `http://localhost:3000/auth/google/callback`. For the hosted site also
   `https://<your domain>/auth/google/callback`.
3. Copy the two values into `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. The Google button then appears.

If someone uses Google with an email that already has a password account, the account stays, but its old password and
sessions end. Reason: without the email confirmation we do not know who owns an address, but Google does. Otherwise a stranger could register your
address first and later share your account.

## Email confirmation (Gmail)

With a mailbox, a new account works only after its owner clicked the link in our email and logged in with the password.

1. Turn on 2-step verification in the Google account that shall send the emails, best a separate one for the project.
2. Create an app password at https://myaccount.google.com/apppasswords. It is made for programs; never use the normal
   password.
3. Put the address into `SMTP_USER` and the 16 letters without spaces into `SMTP_PASSWORD`, then restart. The log says
   `mail_ready`, or `mail_login_failed` if something is wrong. Another mail provider works too: set `SMTP_HOST` (port 587).

The link works for 24 hours. Who logs in without having confirmed gets a new one; this also applies to accounts from
before. Accounts with Google need no link, because Google already checked the address. The hosted site needs a domain
in `SITE_ADDRESS`, otherwise the links point to the wrong address.

Why the password is needed after the click: a stranger could register your address. If the click alone were enough, you
would confirm the stranger's account by accident.

## Bot protection (Arcjet)

Create a site at https://app.arcjet.com and copy its key (Configuration, "Project key") into `ARCJET_KEY`. How it works: `bot-protection.md`.

## Monitoring (healthchecks.io)

1. Create a check at https://healthchecks.io with a period of 5 minutes and a grace time of 10 minutes.
2. Copy its ping address into `HEALTHCHECK_PING_URL`.

The server reports every 5 minutes. If the reports stop, or the database fails, healthchecks.io sends you an email.
`/health` shows the same state in the browser. This watches the login server, without which no page opens; it does not
notice a problem of the web server Caddy alone.

## Accounts

They are in one SQLite file: `server/data/accounts.db`, on the hosted server in the Docker volume `accounts`. Passwords
are stored only as bcrypt hashes. List them (without passwords):

```powershell
cd server
npm run accounts
```

The column `login` says whether the person uses Google or a password.

Where login requests come from is not saved in the database. The server prints one line for each (`login_request`) in the
window of `npm start`, on the hosted server in `docker compose logs auth`: action, result, network and browser. The
internet address is shortened (`203.0.113.x`). With a key, the Arcjet dashboard shows the requests as a web page.

On the hosted server: `docker compose exec auth node src/accounts.js`. The list contains email addresses, keep it private.

Backup on the hosted server, in `/opt/ev-charging`:

```bash
docker compose stop auth && docker compose cp auth:/accounts/accounts.db ./accounts-backup.db && docker compose start auth
```

Nobody can open the pages during these few seconds. The backup contains email addresses: keep it private and out of Git.

There is no "forgot password" yet.

## Error handling

Every error ends in `server/src/middleware/error.middleware.js`. The visitor gets a short message and a `requestId`; the
details are only in the server log, under the same `requestId`:

```json
{ "error": { "code": "wrong_login", "message": "Email or password is wrong.", "requestId": "..." } }
```
