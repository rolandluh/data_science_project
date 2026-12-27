// Arcjet: detects bots and common attacks, and keeps a second token bucket. Rules: docs/security/bot-protection.md
import arcjet, { detectBot, shield, tokenBucket } from "@arcjet/node";

import { AppError } from "../errors.js";
import { ALLOWED_BOTS, LIMITS } from "../limits.js";
import { log } from "../log.js";

export function createArcjet({ key, mode }) {
  return arcjet({
    key,
    rules: [
      shield({ mode }),
      detectBot({ mode, allow: ALLOWED_BOTS }),
      tokenBucket({ mode, ...LIMITS.auth }),
    ],
  });
}

// What Arcjet gets to see: never the login cookie
function withoutCookie(req) {
  const { cookie: _cookie, ...headers } = req.headers;
  return { method: req.method, url: req.originalUrl, httpVersion: req.httpVersion, headers, socket: req.socket };
}

/** `client` is null without ARCJET_KEY; then only our own rate limit protects the server. */
export function botProtection(client) {
  return async (req, res, next) => {
    if (!client) return next();
    let decision;
    try {
      decision = await client.protect(withoutCookie(req), { requested: 1, ipSrc: req.ip });
    } catch (error) {
      log("error", "arcjet_failed", { message: error.message });
      return next(); // an Arcjet outage must not lock everybody out; our own rate limit still runs
    }
    if (decision.isErrored()) log("error", "arcjet_failed", { message: decision.reason.message });
    if (!decision.isDenied()) return next();
    log("warn", "blocked", { reason: decision.reason.type, path: req.baseUrl + req.path });
    if (decision.reason.isRateLimit()) {
      throw new AppError(429, "too_many_requests", "Too many attempts. Please try again in a minute.", { "Retry-After": "60" });
    }
    throw new AppError(403, "blocked", "This request looks automated and was blocked.");
  };
}
