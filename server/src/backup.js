// One copy of the accounts per day (UTC), kept for BACKUP_DAYS days. Off without BACKUP_DIR. Restore: docs/security/setup.md
import { mkdirSync, readdirSync, renameSync, rmSync } from "node:fs";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";

import { log } from "./log.js";

export const BACKUP_DAYS = 14; // also stated in public/privacy.html
const CHECK_EVERY_MS = 60 * 60 * 1000;
const NAME = /^accounts-\d{4}-\d{2}-\d{2}\.db$/;

const fileOf = (date) => `accounts-${date.toISOString().slice(0, 10)}.db`;

/** Number of accounts in a copy; throws if the file is damaged. */
function checkCopy(file) {
  const copy = new DatabaseSync(file, { readOnly: true });
  try {
    if (copy.prepare("PRAGMA integrity_check").get().integrity_check !== "ok") throw new Error("the copy is damaged");
    return copy.prepare("SELECT count(*) AS n FROM users").get().n;
  } finally {
    copy.close();
  }
}

/** Makes today's copy if it is missing and deletes copies that are too old. */
export async function backupOnce(db, folder, now = new Date()) {
  mkdirSync(folder, { recursive: true });
  const names = readdirSync(folder).filter((name) => NAME.test(name));
  const today = fileOf(now);
  if (!names.includes(today)) {
    // Complete and checked first, then renamed: a half-written file never looks like a backup
    const unfinished = path.join(folder, "unfinished.db");
    rmSync(unfinished, { force: true });
    await db.backupTo(unfinished);
    const accounts = checkCopy(unfinished);
    renameSync(unfinished, path.join(folder, today));
    log("info", "backup_done", { file: today, accounts });
  }
  const tooOld = fileOf(new Date(now.getTime() - BACKUP_DAYS * 24 * 3600 * 1000));
  for (const name of names) if (name <= tooOld) rmSync(path.join(folder, name));
}

/** Backs up now and then every day. Returns a function that says whether the last try worked (for the monitoring). */
export function startBackups(db, folder) {
  let works = true;
  if (!folder) return () => works;
  const run = async () => {
    try {
      await backupOnce(db, folder);
      works = true;
    } catch (error) {
      works = false;
      log("error", "backup_failed", { message: error.message });
    }
  };
  run();
  setInterval(run, CHECK_EVERY_MS).unref();
  return () => works;
}
