// The whole server over real HTTP, with a database in memory. Google and Arcjet are replaced by small stand-ins.
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { after, test } from "node:test";

import jwt from "jsonwebtoken";

import { createApp } from "../src/app.js";
import { loadConfig } from "../src/config.js";
import { openDatabase } from "../src/db.js";
import { LIMITS } from "../src/limits.js";

const root = mkdtempSync(path.join(tmpdir(), "ev-server-"));
const put = (name, content) => {
  mkdirSync(path.dirname(path.join(root, name)), { recursive: true });
  writeFileSync(path.join(root, name), content);
};
put("app/index.html", "<h1>map</h1>");
put("data/processed/app/sites.json", "[1]");
put("data/processed/model/secret.json", "{}");
put("data/processed/table.parquet", "x");
put(".env", "SECRET=1");

const cleanups = [() => rmSync(root, { recursive: true, force: true })];
after(async () => {
  for (const cleanup of cleanups.reverse()) await cleanup();
});

const SECRET = "test-secret-".repeat(4);
const PERSON = { name: "Ada", email: "ada@example.org", password: "a long test password" };

async function start({ google = null, mailer = null, arcjet = null } = {}) {
  const config = { ...loadConfig({ JWT_SECRET: SECRET }), projectRoot: root };
  const db = openDatabase(":memory:");
  const server = createApp({ config, db, google, mailer, arcjet }).listen(0);
  await new Promise((resolve) => server.once("listening", resolve));
  cleanups.push(() => db.close(), () => new Promise((resolve) => {
    server.close(resolve);
    server.closeAllConnections();
  }));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = (url, { cookie, headers, ...options } = {}) =>
    fetch(base + url, { redirect: "manual", ...options, headers: { ...headers, ...(cookie && { cookie }) } });
  const post = (url, body, options = {}) =>
    call(url, { ...options, method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json", ...options.headers } });
  return { db, call, post };
}

const cookieOf = (response, name = "ev_session") =>
  response.headers.getSetCookie().find((c) => c.startsWith(`${name}=`))?.split(";")[0];

test("register, see the own name, log out, log in again", async () => {
  const { call, post, db } = await start();
  const registered = await post("/auth/register", { ...PERSON, email: " Ada@Example.org " });
  assert.equal(registered.status, 201);
  assert.deepEqual(await registered.json(), { next: "/app/?welcome=1" });
  const setCookie = registered.headers.getSetCookie()[0];
  assert.match(setCookie, /HttpOnly/);
  assert.match(setCookie, /SameSite=Lax/);
  assert.deepEqual(await (await call("/auth/me", { cookie: cookieOf(registered) })).json(), { name: "Ada", guest: false });

  const stored = db.userByEmail("ada@example.org");
  assert.match(stored.password_hash, /^\$2[aby]\$10\$/);

  const out = await post("/auth/logout", {});
  assert.equal(out.status, 204);
  assert.equal(cookieOf(out), "ev_session=");
  assert.equal((await post("/auth/login", PERSON)).status, 200);
});

test("a wrong password and an unknown email give the same answer", async () => {
  const { post } = await start();
  await post("/auth/register", PERSON);
  const wrong = await post("/auth/login", { ...PERSON, password: "not the password" });
  const unknown = await post("/auth/login", { ...PERSON, email: "nobody@example.org" });
  assert.equal(wrong.status, 401);
  assert.equal(unknown.status, 401);
  assert.equal((await wrong.json()).error.message, (await unknown.json()).error.message);
});

test("bad input gets a clear 400, a taken email a 409", async () => {
  const { post } = await start();
  for (const change of [{ email: "no-email" }, { password: "short" }, { password: "ä".repeat(40) }, { name: "" }, { email: { a: 1 } }]) {
    assert.equal((await post("/auth/register", { ...PERSON, ...change })).status, 400, JSON.stringify(change));
  }
  assert.equal((await post("/auth/register", PERSON)).status, 201);
  assert.equal((await post("/auth/register", PERSON)).status, 409);
});

test("pages and data need a login, a guest may see them", async () => {
  const { call, post } = await start();
  const page = await call("/app/?area=1", { headers: { accept: "text/html" } });
  assert.equal(page.status, 302);
  assert.equal(page.headers.get("location"), "/login/?next=%2Fapp%2F%3Farea%3D1");
  assert.equal((await call("/data/processed/app/sites.json")).status, 401);
  assert.equal((await call("/auth/check")).status, 401);

  const cookie = cookieOf(await post("/auth/guest", {}));
  assert.equal((await call("/app/", { cookie })).status, 200);
  assert.equal((await call("/data/processed/app/sites.json", { cookie })).status, 200);
  assert.equal((await call("/auth/check", { cookie })).status, 204);
  assert.deepEqual(await (await call("/auth/me", { cookie })).json(), { name: "Guest", guest: true });
});

test("model files, tables and settings are never served", async () => {
  const { call, post } = await start();
  const cookie = cookieOf(await post("/auth/guest", {}));
  for (const url of ["/data/processed/model/secret.json", "/data/processed/MODEL/secret.json", "/data/processed//model/secret.json",
    "/data/processed/%6dodel/secret.json", "/data/processed/app/%2e%2e/model/secret.json", "/data/processed/app%5c..%5cmodel/secret.json",
    "/data/processed/table.parquet", "/.env", "/app/%2e%2e/.env", "/app/..%2f.env", "/server/package.json"]) {
    const { status } = await call(url, { cookie });
    assert.ok(status >= 400 && status < 500, `${url} gave ${status}`);
  }
});

test("changed, expired, unsigned and foreign tokens are refused", async () => {
  const { call } = await start();
  const guest = { guest: true };
  const tokens = {
    otherSecret: jwt.sign(guest, "x".repeat(40), { audience: "session" }),
    expired: jwt.sign(guest, SECRET, { audience: "session", expiresIn: -1 }),
    unsigned: jwt.sign(guest, null, { audience: "session", algorithm: "none" }),
    otherPurpose: jwt.sign(guest, SECRET, { audience: "google" }),
    otherAlgorithm: jwt.sign(guest, SECRET, { audience: "session", algorithm: "HS512" }),
  };
  for (const [name, token] of Object.entries(tokens)) {
    assert.equal((await call("/auth/me", { cookie: `ev_session=${token}` })).status, 401, name);
  }
});

test("too many password attempts are stopped with a waiting time", async () => {
  const { post } = await start();
  const codes = [];
  let last;
  for (let i = 0; i <= LIMITS.password.capacity; i++) codes.push((last = await post("/auth/login", {})).status);
  assert.deepEqual(codes, [...Array(LIMITS.password.capacity).fill(400), 429]);
  assert.ok(Number(last.headers.get("retry-after")) > 0);
  assert.equal((await post("/auth/guest", {})).status, 200, "a guest can still enter");
});

test("requests started by other websites are refused", async () => {
  const { post } = await start();
  assert.equal((await post("/auth/guest", {}, { headers: { "Sec-Fetch-Site": "cross-site" } })).status, 403);
});

test("errors have one format and never show internals", async () => {
  const { call, db } = await start();
  const missing = await call("/nothing");
  assert.equal(missing.status, 404);
  assert.equal((await missing.json()).error.code, "not_found");

  const broken = await call("/auth/login", { method: "POST", body: "{", headers: { "Content-Type": "application/json" } });
  assert.equal(broken.status, 400);

  db.userByEmail = () => { throw new Error("secret database detail"); };
  const failed = await call("/auth/login", { method: "POST", body: JSON.stringify(PERSON), headers: { "Content-Type": "application/json" } });
  assert.equal(failed.status, 500);
  assert.doesNotMatch(await failed.text(), /secret database detail/);
});

test("health is 200, and 503 when the database fails", async () => {
  const { call, db } = await start();
  assert.equal((await call("/health")).status, 200);
  db.isHealthy = () => false;
  assert.equal((await call("/health")).status, 503);
});

const fakeGoogle = (profile) => ({
  start: () => ({ url: "https://accounts.google.com/x", state: "the-state", verifier: "v" }),
  profile: async () => profile,
});

test("Google login creates the account and returns to the wanted page", async () => {
  const { call } = await start({ google: fakeGoogle({ googleId: "g1", email: "Ada@example.org", verified: true, name: "Ada" }) });
  const begin = await call("/auth/google?next=/explorer/");
  assert.equal(begin.headers.get("location"), "https://accounts.google.com/x");
  const cookie = cookieOf(begin, "ev_google");
  const done = await call("/auth/google/callback?code=c&state=the-state", { cookie });
  assert.equal(done.headers.get("location"), "/explorer/");
  assert.equal((await call("/auth/me", { cookie: cookieOf(done) })).status, 200);

  for (const [url, options] of [["?code=c&state=wrong", { cookie }], ["?code=c&state=the-state", {}], ["?error=access_denied&state=the-state", { cookie }]]) {
    const refused = await call(`/auth/google/callback${url}`, options);
    assert.equal(refused.headers.get("location"), "/login/?error=google", url);
    assert.equal(cookieOf(refused), undefined);
  }
});

test("Google login takes over a password account and ends its old password and sessions", async () => {
  const { call, post } = await start({ google: fakeGoogle({ googleId: "g1", email: PERSON.email, verified: true, name: "Ada" }) });
  const stranger = cookieOf(await post("/auth/register", PERSON));
  const cookie = cookieOf(await call("/auth/google"), "ev_google");
  const owner = cookieOf(await call("/auth/google/callback?code=c&state=the-state", { cookie }));
  assert.equal((await call("/auth/me", { cookie: owner })).status, 200);
  assert.equal((await call("/auth/me", { cookie: stranger })).status, 401);
  assert.equal((await post("/auth/login", PERSON)).status, 401);
});

test("an unverified Google email is refused", async () => {
  const { call } = await start({ google: fakeGoogle({ googleId: "g1", email: PERSON.email, verified: false }) });
  const cookie = cookieOf(await call("/auth/google"), "ev_google");
  assert.equal((await call("/auth/google/callback?code=c&state=the-state", { cookie })).headers.get("location"), "/login/?error=google");
});

function fakeMailer() {
  const sent = [];
  return { sent, sendConfirmation: async (to, link) => { sent.push({ to, token: new URL(link).hash.replace("#confirm=", "") }); } };
}

test("with a mailbox, the account works only after the link in the email", async () => {
  const mailer = fakeMailer();
  const { call, post, db } = await start({ mailer });
  const registered = await post("/auth/register", PERSON);
  assert.equal(registered.status, 202);
  assert.equal(cookieOf(registered), undefined, "no login yet");
  assert.equal(mailer.sent[0].to, PERSON.email);

  const early = await post("/auth/login", PERSON);
  assert.equal(early.status, 403);
  assert.equal((await early.json()).error.code, "email_not_confirmed");
  assert.equal(cookieOf(early), undefined);
  assert.equal(mailer.sent.length, 2, "a new link was sent");

  const { token } = mailer.sent[1];
  assert.equal((await call("/auth/me", { cookie: `ev_session=${token}` })).status, 401, "the link is not a login");
  assert.equal((await post("/auth/login", { ...PERSON, password: "not the password", confirm: token })).status, 401);
  assert.equal(db.userByEmail(PERSON.email).email_verified, 0);

  const confirmed = await post("/auth/login", { ...PERSON, confirm: token });
  assert.equal(confirmed.status, 200);
  assert.ok(cookieOf(confirmed));
  assert.equal((await post("/auth/login", PERSON)).status, 200, "later without the link");
  assert.equal((await post("/auth/register", PERSON)).status, 409, "a confirmed account cannot be replaced");
});

test("wrong, expired and foreign links do not confirm an email", async () => {
  const { post, db } = await start({ mailer: fakeMailer() });
  await post("/auth/register", PERSON);
  const { id, token_version: version } = db.userByEmail(PERSON.email);
  const link = (content, options) => jwt.sign(content, SECRET, { audience: "confirm", ...options });
  const wrong = [{ a: 1 }, link({ sub: String(id + 1), version }), link({ sub: String(id), version }, { expiresIn: -1 }), link({ sub: String(id), version }, { audience: "session" })];
  for (const confirm of wrong) assert.notEqual((await post("/auth/login", { ...PERSON, confirm })).status, 200);
  assert.equal(db.userByEmail(PERSON.email).email_verified, 0);
});

test("a stranger who registers an address first cannot keep it", async () => {
  const mailer = fakeMailer();
  const { post } = await start({ mailer });
  const stranger = { ...PERSON, password: "password of a stranger" };
  await post("/auth/register", stranger);
  assert.equal((await post("/auth/register", PERSON)).status, 202);
  const [old, current] = mailer.sent;
  assert.equal((await post("/auth/login", { ...stranger, confirm: current.token })).status, 401);
  assert.equal((await post("/auth/login", { ...PERSON, confirm: old.token })).status, 403, "the first link is void");
  assert.equal((await post("/auth/login", { ...PERSON, confirm: current.token })).status, 200);
});

test("one address gets only a few emails, and a mail failure is reported", async () => {
  const mailer = fakeMailer();
  const { post } = await start({ mailer });
  for (let i = 0; i < LIMITS.mail.capacity; i++) assert.equal((await post("/auth/register", PERSON)).status, 202);
  assert.equal((await post("/auth/register", PERSON)).status, 429);
  assert.equal(mailer.sent.length, LIMITS.mail.capacity);

  mailer.sendConfirmation = async () => { throw new Error("mailbox detail"); };
  const failed = await post("/auth/register", { ...PERSON, email: "other@example.org" });
  assert.equal(failed.status, 502);
  assert.doesNotMatch(await failed.text(), /mailbox detail/);
});

test("the server log shows how and from where people log in, without email or full address", async (t) => {
  const { call, post } = await start({ google: fakeGoogle({ googleId: "g1", email: PERSON.email, verified: true, name: "Ada" }) });
  const lines = [];
  t.mock.method(console, "log", (line) => lines.push(line));
  await post("/auth/guest", {}, { headers: { "User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/140.0 Safari/537.36" } });
  await post("/auth/login", PERSON);
  const cookie = cookieOf(await call("/auth/google"), "ev_google");
  await call("/auth/google/callback?code=c&state=the-state", { cookie });
  await call("/auth/google/callback?error=access_denied");
  await call("/auth/me");
  const seen = lines.map((line) => JSON.parse(line)).filter((entry) => entry.event === "login_request");
  assert.deepEqual(seen.map(({ action, ok, from }) => [action, ok, from]), [
    ["guest", true, "127.0.0.x"], ["login", false, "127.0.0.x"], ["google", true, "127.0.0.x"], ["google", false, "127.0.0.x"],
  ]);
  assert.equal(seen[0].browser, "Chrome, Windows");
  assert.ok(!lines.join().includes(PERSON.email));
});

test("Google accounts cannot be replaced by a registration", async () => {
  const google = fakeGoogle({ googleId: "g1", email: PERSON.email, verified: true, name: "Ada" });
  const { call, post } = await start({ google, mailer: fakeMailer() });
  const cookie = cookieOf(await call("/auth/google"), "ev_google");
  await call("/auth/google/callback?code=c&state=the-state", { cookie });
  assert.equal((await post("/auth/register", PERSON)).status, 409);
});

const fakeArcjet = (type, seen = []) => ({
  protect: async (req) => {
    seen.push(req);
    if (type === "OUTAGE") throw new Error("no connection");
    return { isErrored: () => false, isDenied: () => type !== "ALLOW", reason: { type, isRateLimit: () => type === "RATE_LIMIT" } };
  },
});

test("Arcjet decisions: bot 403, rate limit 429, outage lets people in", async () => {
  for (const [type, status] of [["BOT", 403], ["RATE_LIMIT", 429], ["ALLOW", 200], ["OUTAGE", 200]]) {
    const { post } = await start({ arcjet: fakeArcjet(type) });
    assert.equal((await post("/auth/guest", {})).status, status, type);
  }
});

test("Arcjet never receives the login cookie", async () => {
  const seen = [];
  const { post } = await start({ arcjet: fakeArcjet("ALLOW", seen) });
  await post("/auth/guest", {}, { cookie: "ev_session=abc" });
  assert.equal(seen.length, 1);
  assert.equal(seen[0].headers.cookie, undefined);
  assert.equal(seen[0].url, "/auth/guest");
});
