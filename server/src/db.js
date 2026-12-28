// Accounts in one SQLite file (built into Node.js, no database server needed).
import { mkdirSync } from "node:fs";
import path from "node:path";
import { backup, DatabaseSync } from "node:sqlite";

export function openDatabase(file) {
  if (file !== ":memory:") mkdirSync(path.dirname(file), { recursive: true });
  const db = new DatabaseSync(file);
  db.exec(`
    PRAGMA busy_timeout = 5000;
    PRAGMA foreign_keys = ON;
    PRAGMA secure_delete = ON; -- overwrite deleted accounts in the file
    CREATE TABLE IF NOT EXISTS users (
      id            INTEGER PRIMARY KEY,
      email         TEXT NOT NULL UNIQUE,
      name          TEXT NOT NULL,
      password_hash TEXT,                        -- empty for accounts that only use Google
      google_id     TEXT UNIQUE,
      token_version INTEGER NOT NULL DEFAULT 0,  -- raising it ends all sessions of the account
      created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      email_verified INTEGER NOT NULL DEFAULT 0  -- 1 = the owner opened the link in our email, or uses Google
    ) STRICT;
    -- The bookmarked sites of an account ("My sites"), one list as JSON. Deleting the account deletes its list
    CREATE TABLE IF NOT EXISTS saved_sites (
      user_id       INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
      sites         TEXT NOT NULL
    ) STRICT;`);
  // Databases from before the email confirmation
  if (!db.prepare("PRAGMA table_info(users)").all().some((column) => column.name === "email_verified")) {
    db.exec("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0");
  }

  const byId = db.prepare("SELECT * FROM users WHERE id = ?");
  const byEmail = db.prepare("SELECT * FROM users WHERE email = ?");
  const byGoogle = db.prepare("SELECT * FROM users WHERE google_id = ?");
  // SQLite gives the number of a deleted account to a new one. The random version keeps old logins and links out of it
  const insert = db.prepare(`INSERT INTO users (email, name, password_hash, google_id, email_verified, token_version)
                             VALUES (?, ?, ?, ?, ?, abs(random() % 1000000000000))
                             ON CONFLICT DO NOTHING RETURNING *`);
  const link = db.prepare(`UPDATE users SET google_id = ?, password_hash = NULL, email_verified = 1, token_version = token_version + 1
                           WHERE id = ? RETURNING *`);
  const replace = db.prepare(`UPDATE users SET name = ?, password_hash = ?, token_version = token_version + 1
                              WHERE email = ? AND email_verified = 0 AND google_id IS NULL RETURNING *`);
  const confirm = db.prepare("UPDATE users SET email_verified = 1 WHERE id = ?");
  const newPassword = db.prepare(`UPDATE users SET password_hash = ?, email_verified = 1, token_version = token_version + 1
                                  WHERE id = ? AND token_version = ? RETURNING *`);
  const remove = db.prepare("DELETE FROM users WHERE id = ?");
  const savedSites = db.prepare("SELECT sites FROM saved_sites WHERE user_id = ?");
  const saveSites = db.prepare(`INSERT INTO saved_sites (user_id, sites) VALUES (?, ?)
                                ON CONFLICT (user_id) DO UPDATE SET sites = excluded.sites`);
  const all = db.prepare("SELECT * FROM users ORDER BY id");
  const ping = db.prepare("SELECT 1");

  return {
    userById: (id) => byId.get(id),
    userByEmail: (email) => byEmail.get(email),
    /** The new user, or undefined if the email is taken. */
    createUser: ({ email, name, passwordHash = null, googleId = null }) => insert.get(email, name, passwordHash, googleId, 0),
    /** A new registration for an address nobody confirmed yet wins over the old one. Undefined if it is confirmed. */
    replaceUnconfirmed: ({ email, name, passwordHash }) => replace.get(name, passwordHash, email),
    confirmEmail: (id) => confirm.run(id),
    /** For the link in our email, which proves the address. Undefined if the link was already used (`version` is old). */
    setPassword: ({ id, version, passwordHash }) => newPassword.get(passwordHash, id, version),
    deleteUser: (id) => remove.run(id),
    savedSites: (userId) => JSON.parse(savedSites.get(userId)?.sites ?? "[]"),
    saveSites: (userId, sites) => saveSites.run(userId, JSON.stringify(sites)),
    /** A complete copy in a new file, also while people log in. */
    backupTo: (file) => backup(db, file),
    allUsers: () => all.all(),
    /** Find or create the account of a verified Google profile.
     *  We never check that a password account owns its email address, but Google does. So when Google proves the owner,
     *  the old password and sessions end: a stranger could have registered that address before. */
    googleUser({ googleId, email, name }) {
      const known = byGoogle.get(googleId);
      if (known) return known;
      const sameEmail = byEmail.get(email);
      return sameEmail ? link.get(googleId, sameEmail.id) : insert.get(email, name, null, googleId, 1);
    },
    isHealthy() {
      try {
        return Boolean(ping.get());
      } catch {
        return false;
      }
    },
    close: () => db.close(),
  };
}
