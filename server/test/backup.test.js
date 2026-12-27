import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";

import { BACKUP_DAYS, backupOnce, startBackups } from "../src/backup.js";
import { openDatabase } from "../src/db.js";
import { resetMail } from "../src/mail.js";

const ADA = { email: "ada@example.org", name: "Ada", passwordHash: "hash" };

test("one backup per day, kept for two weeks, and it can be restored", async () => {
  const folder = mkdtempSync(path.join(tmpdir(), "ev-backup-"));
  const db = openDatabase(path.join(folder, "accounts.db"));
  const copies = path.join(folder, "copies");
  db.createUser(ADA);
  await backupOnce(db, copies, new Date("2027-01-01T10:00:00Z"));
  db.createUser({ ...ADA, email: "eve@example.org" });
  await backupOnce(db, copies, new Date("2027-01-01T11:00:00Z")); // same day: the first copy stays
  writeFileSync(path.join(copies, "notes.txt"), "not ours");

  const restored = openDatabase(path.join(copies, "accounts-2027-01-01.db"));
  assert.deepEqual(restored.allUsers().map((user) => user.email), [ADA.email]);
  restored.close();

  for (let day = 2; day <= BACKUP_DAYS + 1; day++) await backupOnce(db, copies, new Date(Date.UTC(2027, 0, day)));
  const names = readdirSync(copies).filter((name) => name.endsWith(".db")).sort();
  assert.equal(names.length, BACKUP_DAYS);
  assert.equal(names[0], "accounts-2027-01-02.db");
  assert.ok(existsSync(path.join(copies, "notes.txt")), "other files are never deleted");
  db.close();
  rmSync(folder, { recursive: true });
});

test("a failed backup is reported to the monitoring", async () => {
  const folder = mkdtempSync(path.join(tmpdir(), "ev-backup-"));
  const works = startBackups({ backupTo: async () => { throw new Error("disk full"); } }, folder);
  await new Promise((resolve) => setTimeout(resolve, 50));
  assert.equal(works(), false);
  assert.equal(startBackups(null, null)(), true, "without a folder there is nothing to report");
  rmSync(folder, { recursive: true });
});

test("the email for a new password contains the link as text and as a button", () => {
  const { text, html } = resetMail("http://localhost:3000/login/#reset=abc");
  for (const body of [text, html]) assert.ok(body.includes("http://localhost:3000/login/#reset=abc"));
});
