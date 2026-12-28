# Bot protection and rate limits

All numbers are in `server/src/limits.js`. If you change them there, change the tables here too.

## Token bucket

Every visitor has a bucket with tokens. One request costs one token. Without a token the server answers
`429 Too Many Requests` and says how many seconds to wait (`Retry-After`).

- **Capacity:** the most tokens a bucket can hold, so the most requests at once.
- **Refill rate:** how many tokens come back each time.
- **Refill interval:** how often they come back, in seconds.

| Bucket | Used for | Capacity | Refill rate | Refill interval |
|---|---|---|---|---|
| `password` | Log in, create account, forgot and new password, delete account (shared) | 10 | 5 | 60 s |
| `mail` | Emails to one address, whoever asks | 3 | 1 | 600 s |
| `auth` | All login actions together: log in, create account, guest, Google | 60 | 30 | 60 s |
| `pages` | Everything except `/health` | 2000 | 1000 | 60 s |
| `api` | Results from the database (`/api/`) | 120 | 60 | 60 s |
| `saved` | Reading and saving the bookmarked sites (`/auth/saved`) | 240 | 120 | 60 s |
| `errors` | Error reports of the pages (`/log-error`) | 60 | 30 | 60 s |

Example for `password`: 10 attempts at once are fine, the 11th is refused. After 60 seconds 5 more are possible. One
address can therefore try at most about 7,200 passwords a day.

**Why these numbers.** They are our assumption, not measured. Password guessing must be slow, but a class behind one
university address must still get in: 60 people can enter as guests at once. If many people log in with a password from
the same address at the same moment, they have to wait; then raise `password.capacity`.

**Who is one visitor?** One IPv4 address, or one IPv6 network (/64), because one home connection owns a whole IPv6
network and could otherwise change its address for every attempt.

## The order of the checks

A request to log in passes these steps. The first one that says no ends it.

1. **Same website?** A request started by another website gets `403`.
2. **Our own token buckets** (`server/src/tokenBucket.js`). They always run, without any account or internet.
3. **Arcjet** (only with `ARCJET_KEY`):
   - *Shield* recognises common attacks, for example database commands in the address.
   - *Bot detection* blocks automated programs with `403`. Search engines and monitoring services may pass.
   - *Token bucket* with the `auth` numbers. Arcjet counts on its side, so the count survives a restart.
4. **Input check:** email, name, password (10 characters to 72 bytes), at most 5 KB.
5. **Password check** with bcrypt, slow on purpose (about 0.15 s).

Why two token buckets: Arcjet needs a key and the internet. If Arcjet does not answer, we let people in so that an
Arcjet outage does not lock everybody out. Our own bucket still protects the login in that case.

## Limits outside the login

| Request | Where it is counted |
|---|---|
| Pages, map data, login check | `server/src/app.js`, bucket `pages` |
| `/auth/saved` (saved sites of an account) | `server/src/routes/saved.routes.js`, bucket `saved` |
| `/api/` and `/log-error` on the hosted site | The web server Caddy first asks `/auth/limit/api` or `/auth/limit/errors` (`deploy/Caddyfile`) |

`/health` is not limited, because the monitoring must always get an answer. Arcjet is asked only for login actions; asking
it for every file would make the map slow.

## What the browser may load

The map pages send a Content-Security-Policy, a list of allowed sources (`server/src/contentPolicy.js`). The browser
blocks everything else, so foreign code that got into a page could not run. A new library, map or picture source must be
added there and in `deploy/Caddyfile`. A test compares the two and looks for libraries that are missing.

## Test mode and live mode

`ARCJET_MODE=DRY_RUN` only records what would be blocked (default on your computer). `LIVE` blocks (default on the
server). In live mode Arcjet also blocks HTTPie and curl, because they are automated programs.

## Privacy

Arcjet is an outside company. For each login action it receives the visitor's internet address, the page address and
the browser's request headers. We remove the login cookie first and never send passwords or email addresses. The
privacy page (`server/public/privacy.html`) names Arcjet.

## Limits

- Our own counters are in memory: a restart of the server clears them, and a second server would count separately.
- An attacker with many addresses gets many buckets.
- Anyone can continue as a guest, so this protects the server and the accounts, not the content of the pages.
