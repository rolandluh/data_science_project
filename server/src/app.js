// Builds the server from its parts. The order matters: security headers, routes, then the error handling at the end.
import express from "express";
import helmet from "helmet";

import { PAGE_POLICY } from "./contentPolicy.js";
import { LIMITS } from "./limits.js";
import { botProtection } from "./middleware/arcjet.middleware.js";
import { errorHandler, notFound } from "./middleware/error.middleware.js";
import { rateLimit } from "./middleware/rateLimit.middleware.js";
import { authRoutes } from "./routes/auth.routes.js";
import { pageRoutes } from "./routes/pages.routes.js";
import { savedRoutes } from "./routes/saved.routes.js";

// The map tiles need the site's address (Referer), and the pages embed Google Street View
const common = { referrerPolicy: { policy: "strict-origin-when-cross-origin" } };
const loginHeaders = helmet({
  ...common,
  // The hosted site may run on plain HTTP until it has a domain, so do not force HTTPS here
  contentSecurityPolicy: { directives: { "default-src": ["'self'"], "style-src": ["'self'"], "upgrade-insecure-requests": null } },
});
const otherHeaders = helmet({ ...common, contentSecurityPolicy: false });
const pageHeaders = (req, res, next) => {
  res.set("Content-Security-Policy", PAGE_POLICY);
  otherHeaders(req, res, next);
};

export function createApp({ config, db, google = null, mailer = null, arcjet = null }) {
  const app = express();
  app.set("trust proxy", config.trustProxy);
  app.use((req, res, next) => (/^\/(login|auth)(\/|$)/.test(req.path) ? loginHeaders : pageHeaders)(req, res, next));
  app.get("/health", (req, res) => {
    const ok = db.isHealthy();
    res.status(ok ? 200 : 503).json({ status: ok ? "ok" : "database error", uptimeSeconds: Math.round(process.uptime()) });
  });
  app.use(rateLimit(LIMITS.pages));
  app.use("/auth/saved", savedRoutes({ config, db }));
  app.use("/auth", authRoutes({ config, db, google, mailer, protect: botProtection(arcjet) }));
  app.use(pageRoutes({ config, db }));
  app.use(notFound);
  app.use(errorHandler);
  return app;
}
