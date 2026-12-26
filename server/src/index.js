// Start: npm start (settings: server/.env, see server/.env.example)
import { createApp } from "./app.js";
import { loadConfig } from "./config.js";
import { openDatabase } from "./db.js";
import { createGoogle } from "./google.js";
import { log } from "./log.js";
import { createArcjet } from "./middleware/arcjet.middleware.js";
import { startMonitor } from "./monitor.js";

process.on("uncaughtException", (error) => {
  log("error", "crash", { stack: error.stack });
  process.exit(1); // the state is unknown now; Docker starts a fresh server
});

const config = loadConfig();
const db = openDatabase(config.dbPath);
const app = createApp({
  config,
  db,
  google: config.google && createGoogle(config.google, config.baseUrl),
  arcjet: config.arcjet && createArcjet(config.arcjet),
});

const server = app.listen(config.port, (error) => {
  if (error) {
    log("error", "start_failed", { message: error.code === "EADDRINUSE" ? `Port ${config.port} is already in use` : error.message });
    process.exit(1);
  }
  log("info", "started", {
    open: `${config.baseUrl}/app/`,
    google: Boolean(config.google),
    arcjet: config.arcjet?.mode ?? "off (no ARCJET_KEY)",
    monitoring: Boolean(config.healthcheckUrl),
  });
  if (config.production && !config.secureCookies) log("warn", "no_https", { message: "Passwords travel unencrypted. Set a domain and BASE_URL=https://..." });
});
startMonitor(config.healthcheckUrl, db.isHealthy);

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => {
    server.close(() => {
      db.close();
      process.exit(0);
    });
    setTimeout(() => process.exit(0), 5000).unref();
  });
}
