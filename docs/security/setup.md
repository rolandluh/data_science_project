# Login server: setup

Start it on your computer (PowerShell, in the project folder):

```powershell
cd server
npm install
npm start
```

Open http://localhost:3000/. Accounts with email and password and the guest button work at once. The three services
below are optional and free to start with. Put their keys into `server/.env` (copy `server/.env.example`; Git ignores it) and
start the server again. On the hosted server the same names go into `/opt/ev-charging/.env`, then `docker compose up -d`.

## Google login

1. Open https://console.cloud.google.com, create a project, then a client ID of the type "Web application".
2. Authorised redirect address: `http://localhost:3000/auth/google/callback`. For the hosted site also
   `https://<your domain>/auth/google/callback`.
3. Copy the two values into `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. The Google button then appears.

If someone uses Google with an email that already has a password account, the account stays, but its old password and
sessions end. Reason: we never check who owns an email address, Google does. Otherwise a stranger could register your
address first and later share your account.

## Bot protection (Arcjet)

Create a site at https://app.arcjet.com and copy its key into `ARCJET_KEY`. How it works: `bot-protection.md`.

## Monitoring (healthchecks.io)

1. Create a check at https://healthchecks.io with a period of 5 minutes and a grace time of 10 minutes.
2. Copy its ping address into `HEALTHCHECK_PING_URL`.

The server reports every 5 minutes. If the reports stop, or the database fails, healthchecks.io sends you an email.
`/health` shows the same state in the browser. This watches the login server, without which no page opens; it does not
notice a problem of the web server Caddy alone.

## Accounts

They are in one SQLite file: `server/data/accounts.db`, on the hosted server in the Docker volume `accounts`. Passwords
are stored only as bcrypt hashes. Backup on the hosted server, in `/opt/ev-charging`:

```bash
docker compose stop auth && docker compose cp auth:/accounts/accounts.db ./accounts-backup.db && docker compose start auth
```

Nobody can open the pages during these few seconds. The backup contains email addresses: keep it private and out of Git.

There is no "forgot password" and no email confirmation, because the server cannot send emails.

## Error handling

Every error ends in `server/src/middleware/error.middleware.js`. The visitor gets a short message and a `requestId`; the
details are only in the server log, under the same `requestId`:

```json
{ "error": { "code": "wrong_login", "message": "Email or password is wrong.", "requestId": "..." } }
```
