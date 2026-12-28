// The bookmarked sites of an account ("My sites" on the map page). Guests keep their list in the browser.
import express, { Router } from "express";

import { AppError } from "../errors.js";
import { LIMITS } from "../limits.js";
import { requireLogin, sameSiteOnly } from "../middleware/auth.middleware.js";
import { rateLimit } from "../middleware/rateLimit.middleware.js";
import { savedInput } from "../validate.js";

export function savedRoutes({ config, db }) {
  const router = Router();
  router.use((req, res, next) => {
    res.set("Cache-Control", "no-store");
    next();
  }, sameSiteOnly, rateLimit(LIMITS.saved), requireLogin({ config, db }), (req, res, next) => {
    if (req.user.guest) throw new AppError(403, "no_account", "Guests have no account to save sites in.");
    next();
  });
  router.get("/", (req, res) => res.json({ sites: db.savedSites(req.user.id) }));
  router.put("/", express.json({ limit: "20kb" }), (req, res) => {
    db.saveSites(req.user.id, savedInput(req.body));
    res.sendStatus(204);
  });
  return router;
}
