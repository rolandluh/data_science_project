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
| `password` | Log in, create account (shared) | 10 | 5 | 60 s |
| `mail` | Confirmation emails to one address, whoever asks | 3 | 1 | 600 s |
| `auth` | All login actions together: log in, create account, guest, Google | 60 | 30 | 60 s |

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

## What is not limited

Pages, map data and the login check (`/auth/check`). One visit loads many files, so a limit there would hit normal
visitors first, and asking Arcjet for every file would make the map slow. These files need a login or guest session,
and starting sessions is limited.

## Test mode and live mode

`ARCJET_MODE=DRY_RUN` only records what would be blocked (default on your computer). `LIVE` blocks (default on the
server). In live mode Arcjet also blocks HTTPie and curl, because they are automated programs.

## Privacy

Arcjet is an outside company. For each login action it receives the visitor's internet address, the page address and
the browser's request headers. We remove the login cookie first and never send passwords or email addresses. Mention
Arcjet in a privacy notice before you use a key on the public site.

## Limits

- Our own counters are in memory: a restart of the server clears them, and a second server would count separately.
- An attacker with many addresses gets many buckets.
- Anyone can continue as a guest, so this protects the server and the accounts, not the content of the pages.
