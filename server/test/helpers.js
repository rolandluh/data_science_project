// The whole server over real HTTP, with a database in memory. Google and Arcjet are replaced by small stand-ins.
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { after } from "node:test";

import { createApp } from "../src/app.js";
import { loadConfig } from "../src/config.js";
import { openDatabase } from "../src/db.js";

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

export const SECRET = "test-secret-".repeat(4);
export const PERSON = { name: "Ada", email: "ada@example.org", password: "a long test password" };

export async function start({ google = null, mailer = null, arcjet = null } = {}) {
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

export const cookieOf = (response, name = "ev_session") =>
  response.headers.getSetCookie().find((c) => c.startsWith(`${name}=`))?.split(";")[0];

export const fakeGoogle = (profile) => ({
  start: () => ({ url: "https://accounts.google.com/x", state: "the-state", verifier: "v" }),
  profile: async () => profile,
});

export function fakeMailer() {
  const sent = [];
  const keep = async (to, link) => { sent.push({ to, token: new URL(link).hash.split("=")[1] }); };
  return { sent, sendConfirmation: keep, sendReset: keep };
}
