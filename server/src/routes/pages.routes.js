// The pages and their data, for running without Caddy (your computer). Same rules as deploy/Caddyfile.
import path from "node:path";

import express, { Router } from "express";

import { AppError } from "../errors.js";
import { LIMITS } from "../limits.js";
import { log } from "../log.js";
import { requireLogin } from "../middleware/auth.middleware.js";
import { rateLimit } from "../middleware/rateLimit.middleware.js";

// Plain names only, so "..", "//" or encoded characters cannot lead around the model/ rule
const PUBLIC_DATA = /^\/(?!model\/)(?:[\w-][\w.-]*\/)*[\w-][\w.-]*\.(?:json|geojson)$/i;

const files = (folder) => express.static(folder, { cacheControl: false, setHeaders: (res) => res.set("Cache-Control", "no-cache") });

export function pageRoutes({ config, db }) {
  const router = Router();
  const login = requireLogin({ config, db });
  router.get("/", (req, res) => res.redirect("/app/"));
  router.use("/login", files(config.publicDir));
  for (const page of ["app", "explorer", "mockup"]) router.use(`/${page}`, login, files(path.join(config.projectRoot, page)));
  // Only the JSON files the pages read: no model files, no tables, no raw data
  router.use("/data/processed", login, (req, res, next) => {
    if (!PUBLIC_DATA.test(req.path)) {
      throw new AppError(404, "not_found", "This file is not public.");
    }
    next();
  }, files(path.join(config.projectRoot, "data", "processed")));
  router.post("/log-error", rateLimit(LIMITS.errors), express.json({ limit: "20kb" }), (req, res) => {
    const cut = (value, length) => String(value ?? "").slice(0, length);
    log("error", "frontend", { message: cut(req.body?.message, 2000), url: cut(req.body?.url, 300), stack: cut(req.body?.stack, 4000) });
    res.sendStatus(204);
  });
  return router;
}
