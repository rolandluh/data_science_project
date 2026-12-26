// Accounts in one SQLite file (built into Node.js, no database server needed).
import { mkdirSync } from "node:fs";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";

export function openDatabase(file) {
  if (file !== ":memory:") mkdirSync(path.dirname(file), { recursive: true });
  const db = new DatabaseSync(file);
  db.exec(`
    PRAGMA busy_timeout = 5000;
    CREATE TABLE IF NOT EXISTS users (
      id            INTEGER PRIMARY KEY,
      email         TEXT NOT NULL UNIQUE,
      name          TEXT NOT NULL,
      password_hash TEXT,                        -- empty for accounts that only use Google
      google_id     TEXT UNIQUE,
      token_version INTEGER NOT NULL DEFAULT 0,  -- raising it ends all sessions of the account
      created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    ) STRICT;`);

  const byId = db.prepare("SELECT * FROM users WHERE id = ?");
  const byEmail = db.prepare("SELECT * FROM users WHERE email = ?");
  const byGoogle = db.prepare("SELECT * FROM users WHERE google_id = ?");
  const insert = db.prepare(`INSERT INTO users (email, name, password_hash, google_id) VALUES (?, ?, ?, ?)
                             ON CONFLICT DO NOTHING RETURNING *`);
  const link = db.prepare(`UPDATE users SET google_id = ?, password_hash = NULL, token_version = token_version + 1
                           WHERE id = ? RETURNING *`);
  const ping = db.prepare("SELECT 1");

  return {
    userById: (id) => byId.get(id),
    userByEmail: (email) => byEmail.get(email),
    /** The new user, or undefined if the email is taken. */
    createUser: ({ email, name, passwordHash = null, googleId = null }) => insert.get(email, name, passwordHash, googleId),
    /** Find or create the account of a verified Google profile.
     *  We never check that a password account owns its email address, but Google does. So when Google proves the owner,
     *  the old password and sessions end: a stranger could have registered that address before. */
    googleUser({ googleId, email, name }) {
      const known = byGoogle.get(googleId);
      if (known) return known;
      const sameEmail = byEmail.get(email);
      return sameEmail ? link.get(googleId, sameEmail.id) : insert.get(email, name, null, googleId);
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
