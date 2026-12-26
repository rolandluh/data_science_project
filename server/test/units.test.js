import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { test } from "node:test";

import { loadConfig } from "../src/config.js";
import { openDatabase } from "../src/db.js";
import { createGoogle } from "../src/google.js";
import { confirmationMail } from "../src/mail.js";
import { visitorKey } from "../src/middleware/rateLimit.middleware.js";
import { browserName, networkOf } from "../src/middleware/requestLog.middleware.js";
import { reportHealth } from "../src/monitor.js";
import { TokenBucket } from "../src/tokenBucket.js";
import { safeNext } from "../src/validate.js";

test("token bucket: burst, refill per interval, never above the capacity", () => {
  let now = 0;
  const bucket = new TokenBucket({ capacity: 3, refillRate: 2, interval: 60 }, () => now);
  const take = () => bucket.take("a").allowed;
  assert.deepEqual([take(), take(), take(), take()], [true, true, true, false]);
  now = 59_000;
  assert.deepEqual(bucket.take("a"), { allowed: false, remaining: 0, retryAfter: 1 });
  now = 60_000;
  assert.deepEqual([take(), take(), take()], [true, true, false]);
  now = 3_600_000;
  assert.deepEqual([take(), take(), take(), take()], [true, true, true, false]);
  assert.equal(bucket.take("b").allowed, true, "visitors do not share a bucket");
});

test("one visitor is one IPv4 address or one IPv6 /64 network", () => {
  assert.equal(visitorKey("::ffff:10.0.0.1"), "10.0.0.1");
  assert.equal(visitorKey("2001:db8:1:2::1"), visitorKey("2001:db8:1:2:ffff:1:2:3"));
  assert.equal(visitorKey("2001:0db8::1"), visitorKey("2001:db8:0:0:5::"));
  assert.notEqual(visitorKey("2001:db8:1:2::1"), visitorKey("2001:db8:1:3::1"));
});

test("the request log shortens addresses and names browsers", () => {
  assert.equal(networkOf("::ffff:203.0.113.77"), "203.0.113.x");
  assert.equal(networkOf("2001:db8:1:2::5"), "2001:db8:1::/48");
  assert.equal(networkOf("::1"), "this computer");
  assert.equal(browserName("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Mobile Safari/604.1"), "Safari, iPhone");
  assert.equal(browserName("Mozilla/5.0 (Linux; Android 15) Chrome/140.0 Mobile Safari/537.36"), "Chrome, Android");
  assert.equal(browserName("Mozilla/5.0 (Windows NT 10.0) Chrome/140.0 Safari/537.36 Edg/140.0"), "Edge, Windows");
  assert.equal(browserName("HTTPie/3.2.4"), "HTTPie/3.2.4");
  assert.equal(browserName(undefined), "unknown");
});

test("after the login only pages of this website are opened", () => {
  for (const bad of ["https://evil.example/app/", "//evil.example/app/", "/\\evil.example/app/", "/app/..//evil.example", "javascript:alert(1)", undefined, ["/app/"], "http://["]) {
    assert.equal(safeNext(bad), "/app/?welcome=1", String(bad));
  }
  assert.equal(safeNext("/explorer/?a=1"), "/explorer/?a=1");
  assert.equal(safeNext("/app/?a=1"), "/app/?a=1&welcome=1");
});

test("settings are checked at the start", () => {
  assert.throws(() => loadConfig({ NODE_ENV: "production" }), /JWT_SECRET/);
  assert.throws(() => loadConfig({ JWT_SECRET: "short" }), /JWT_SECRET/);
  assert.throws(() => loadConfig({ GOOGLE_CLIENT_ID: "id" }), /GOOGLE_CLIENT_SECRET/);
  assert.throws(() => loadConfig({ SMTP_USER: "me@example.org" }), /SMTP_PASSWORD/);
  assert.throws(() => loadConfig({ ARCJET_MODE: "ON" }), /ARCJET_MODE/);
  assert.equal(loadConfig({ BASE_URL: "https://ev.example.org" }).secureCookies, true);
  assert.equal(loadConfig({}).arcjet, null);
});

test("the address of the Google login has state and the code challenge", () => {
  const { url, state, verifier } = createGoogle({ clientId: "id", clientSecret: "s" }, "http://localhost:3000").start();
  const query = new URL(url).searchParams;
  assert.equal(new URL(url).host, "accounts.google.com");
  assert.equal(query.get("state"), state);
  assert.equal(query.get("redirect_uri"), "http://localhost:3000/auth/google/callback");
  assert.equal(query.get("code_challenge_method"), "S256");
  assert.ok(!url.includes(verifier));
});

test("an older database keeps its accounts and gets the new column", () => {
  const folder = mkdtempSync(path.join(tmpdir(), "ev-db-"));
  const file = path.join(folder, "accounts.db");
  const old = new DatabaseSync(file);
  old.exec(`CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, password_hash TEXT,
              google_id TEXT UNIQUE, token_version INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP) STRICT;
            INSERT INTO users (email, name) VALUES ('ada@example.org', 'Ada');`);
  old.close();
  for (let start = 0; start < 2; start++) {
    const db = openDatabase(file);
    assert.deepEqual(db.allUsers().map((user) => [user.name, user.email_verified]), [["Ada", 0]]);
    db.close();
  }
  rmSync(folder, { recursive: true });
});

test("the confirmation email contains the link as text and as a button", () => {
  const { text, html } = confirmationMail("http://localhost:3000/login/#confirm=abc");
  for (const body of [text, html]) assert.ok(body.includes("http://localhost:3000/login/#confirm=abc"));
});

test("monitoring reports success and failure, and survives an outage", async () => {
  const calls = [];
  const send = async (url) => { calls.push(url); return { ok: true }; };
  await reportHealth("https://hc.example/id", true, send);
  await reportHealth("https://hc.example/id", false, send);
  assert.deepEqual(calls, ["https://hc.example/id", "https://hc.example/id/fail"]);
  await reportHealth("https://hc.example/id", true, async () => { throw new Error("offline"); });
});
