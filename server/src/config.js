// Every setting of the server, read once from the environment and checked. Template: server/.env.example
import { randomBytes } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SERVER_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const MIN_SECRET = 32;

export function loadConfig(env = process.env) {
  const production = env.NODE_ENV === "production";
  const port = Number(env.PORT || 3000);
  if (!Number.isInteger(port) || port < 0 || port > 65535) throw new Error("PORT must be a number between 0 and 65535");

  const baseUrl = new URL(env.BASE_URL || `http://localhost:${port}`); // throws on a malformed address
  let jwtSecret = env.JWT_SECRET || "";
  if (!jwtSecret && !production) jwtSecret = randomBytes(32).toString("hex"); // everyone is logged out at a restart
  if (jwtSecret.length < MIN_SECRET) throw new Error(`JWT_SECRET must have at least ${MIN_SECRET} characters (openssl rand -hex 32)`);

  if (Boolean(env.GOOGLE_CLIENT_ID) !== Boolean(env.GOOGLE_CLIENT_SECRET)) {
    throw new Error("Set both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET, or neither");
  }
  if (Boolean(env.SMTP_USER) !== Boolean(env.SMTP_PASSWORD)) throw new Error("Set both SMTP_USER and SMTP_PASSWORD, or neither");
  const arcjetMode = env.ARCJET_MODE || (production ? "LIVE" : "DRY_RUN");
  if (!["LIVE", "DRY_RUN"].includes(arcjetMode)) throw new Error("ARCJET_MODE must be LIVE or DRY_RUN");

  return {
    production,
    port,
    baseUrl: baseUrl.origin,
    secureCookies: baseUrl.protocol === "https:",
    jwtSecret,
    dbPath: env.DB_PATH || path.join(SERVER_DIR, "data", "accounts.db"),
    backupDir: env.BACKUP_DIR || null,
    contact: env.CONTACT || null, // who is responsible for the site, shown on the privacy page
    projectRoot: path.resolve(SERVER_DIR, ".."),
    publicDir: path.join(SERVER_DIR, "public"),
    // Which proxy may tell us the visitor's address; empty = none (nobody can fake an address)
    trustProxy: env.TRUST_PROXY || false,
    google: env.GOOGLE_CLIENT_ID ? { clientId: env.GOOGLE_CLIENT_ID, clientSecret: env.GOOGLE_CLIENT_SECRET } : null,
    mail: env.SMTP_USER
      ? { host: env.SMTP_HOST || "smtp.gmail.com", user: env.SMTP_USER, password: env.SMTP_PASSWORD }
      : null,
    arcjet: env.ARCJET_KEY ? { key: env.ARCJET_KEY, mode: arcjetMode } : null,
    healthcheckUrl: env.HEALTHCHECK_PING_URL ? new URL(env.HEALTHCHECK_PING_URL).href.replace(/\/$/, "") : null,
  };
}
