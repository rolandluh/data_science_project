// Forgotten password, deleting an account, and the limits and browser rules outside the login
import assert from "node:assert/strict";
import { test } from "node:test";

import jwt from "jsonwebtoken";

import { PAGE_POLICY } from "../src/contentPolicy.js";
import { LIMITS } from "../src/limits.js";
import { cookieOf, fakeGoogle, fakeMailer, PERSON, SECRET, start } from "./helpers.js";

test("a forgotten password: the link works once and ends the old logins", async () => {
  const mailer = fakeMailer();
  const { call, post, db } = await start({ mailer });
  await post("/auth/register", PERSON);
  const old = cookieOf(await post("/auth/login", { ...PERSON, confirm: mailer.sent.pop().token }));

  const known = await post("/auth/forgot", { email: PERSON.email });
  const unknown = await post("/auth/forgot", { email: "nobody@example.org" });
  assert.equal(known.status, 202);
  assert.equal(unknown.status, 202);
  assert.deepEqual(await known.json(), await unknown.json(), "nobody learns who has an account");
  assert.deepEqual(mailer.sent.map(({ to }) => to), [PERSON.email]);

  const { token } = mailer.sent[0];
  const password = "a completely new password";
  assert.equal((await call("/auth/me", { cookie: `ev_session=${token}` })).status, 401, "the link is not a login");
  assert.equal((await post("/auth/reset", { token, password: "short" })).status, 400);
  const saved = await post("/auth/reset", { token, password });
  assert.equal(saved.status, 200);
  assert.equal((await call("/auth/me", { cookie: cookieOf(saved) })).status, 200);
  assert.equal((await call("/auth/me", { cookie: old })).status, 401);
  assert.equal((await post("/auth/reset", { token, password: "a third long password" })).status, 400, "only once");
  assert.equal((await post("/auth/login", PERSON)).status, 401);
  assert.equal((await post("/auth/login", { ...PERSON, password })).status, 200);
  assert.equal(db.allUsers().length, 1);
});

test("wrong, expired and foreign links do not change a password", async () => {
  const { post, db } = await start();
  await post("/auth/register", PERSON);
  const { id, token_version: version } = db.userByEmail(PERSON.email);
  const link = (content, options) => jwt.sign(content, SECRET, { audience: "reset", ...options });
  const wrong = [
    undefined, { a: 1 }, "x", link({ sub: String(id + 1), version }), link({ sub: String(id), version: version + 1 }),
    link({ sub: String(id), version }, { expiresIn: -1 }), link({ sub: String(id), version }, { audience: "confirm" }),
    link({ sub: String(id), version }, { audience: "session" }),
  ];
  for (const token of wrong) assert.equal((await post("/auth/reset", { token, password: "a completely new password" })).status, 400);
  assert.equal((await post("/auth/login", PERSON)).status, 200);
  assert.equal((await post("/auth/forgot", { email: PERSON.email })).status, 404, "off without a mailbox");
});

test("delete the own account: only with the password, and nothing of it stays", async () => {
  const { call, post, db } = await start();
  const cookie = cookieOf(await post("/auth/register", PERSON));
  assert.equal((await post("/auth/delete", { password: PERSON.password })).status, 401, "not logged in");
  for (const password of ["not the password", undefined, { a: 1 }]) {
    assert.equal((await post("/auth/delete", { password }, { cookie })).status, 403);
  }
  const foreign = await post("/auth/delete", { password: PERSON.password }, { cookie, headers: { "Sec-Fetch-Site": "cross-site" } });
  assert.equal(foreign.status, 403, "another website cannot do it");
  assert.equal(db.allUsers().length, 1);

  const { id } = db.userByEmail(PERSON.email);
  const deleted = await post("/auth/delete", { password: PERSON.password }, { cookie });
  assert.deepEqual(await deleted.json(), { next: "/login/?deleted=1" });
  assert.equal(cookieOf(deleted), "ev_session=");
  assert.equal(db.allUsers().length, 0);

  await post("/auth/register", { ...PERSON, name: "Eve", email: "eve@example.org" });
  assert.equal(db.userByEmail("eve@example.org").id, id, "SQLite uses the number again");
  assert.equal((await call("/auth/me", { cookie })).status, 401, "the old cookie does not open the new account");
});

test("guests have nothing to delete, Google accounts need no password", async () => {
  const { call, post, db } = await start({ google: fakeGoogle({ googleId: "g1", email: PERSON.email, verified: true, name: "Ada" }) });
  assert.equal((await post("/auth/delete", {}, { cookie: cookieOf(await post("/auth/guest", {})) })).status, 403);
  const begin = cookieOf(await call("/auth/google"), "ev_google");
  const cookie = cookieOf(await call("/auth/google/callback?code=c&state=the-state", { cookie: begin }));
  assert.equal((await (await call("/auth/me", { cookie })).json()).hasPassword, false);
  assert.equal((await post("/auth/delete", {}, { cookie })).status, 200);
  assert.equal(db.allUsers().length, 0);
});

test("results, error reports and pages are limited too, the health page is not", async () => {
  const { call } = await start();
  const codes = async (url, count) => {
    const seen = {};
    for (let sent = 0; sent < count; sent += 50) {
      await Promise.all(Array.from({ length: Math.min(50, count - sent) }, async () => {
        const response = await call(url);
        await response.arrayBuffer();
        seen[response.status] = (seen[response.status] ?? 0) + 1;
      }));
    }
    return seen;
  };
  // A few more than the capacity may pass, because new requests arrive while the test runs
  const api = await codes("/auth/limit/api", LIMITS.api.capacity + 60);
  assert.ok(api[204] >= LIMITS.api.capacity && api[429] > 0, JSON.stringify(api));
  const errors = await codes("/auth/limit/errors", LIMITS.errors.capacity + 60);
  assert.ok(errors[204] >= LIMITS.errors.capacity && errors[429] > 0, JSON.stringify(errors));
  const pages = await codes("/login/theme.js", LIMITS.pages.capacity + 1000);
  assert.ok(pages[200] > 0 && pages[429] > 0, JSON.stringify(pages));
  assert.equal((await call("/health")).status, 200);
});

test("the map pages tell the browser what it may load", async () => {
  const { call, post } = await start();
  const cookie = cookieOf(await post("/auth/guest", {}));
  assert.equal((await call("/app/", { cookie })).headers.get("content-security-policy"), PAGE_POLICY);
  assert.doesNotMatch(PAGE_POLICY.match(/script-src[^;]*/)[0], /unsafe/);
  assert.doesNotMatch((await call("/login/")).headers.get("content-security-policy"), /unpkg/, "the login page stays strict");
});
