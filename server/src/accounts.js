// Lists the saved accounts: npm run accounts (never shows passwords, not even the hashes)
import { loadConfig } from "./config.js";
import { openDatabase } from "./db.js";

const config = loadConfig();
const db = openDatabase(config.dbPath);
console.log(`Database: ${config.dbPath}`);
console.table(db.allUsers().map((user) => ({
  id: user.id,
  name: user.name,
  email: user.email,
  login: user.google_id ? "Google" : "password",
  emailConfirmed: user.email_verified ? "yes" : "no",
  createdUtc: user.created_at,
})));
db.close();
