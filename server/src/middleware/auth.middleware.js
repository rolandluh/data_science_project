import { AppError } from "../errors.js";
import { readSession } from "../session.js";

/** Lets logged-in users and guests through. Page visits go to the login page, all other requests get a 401.
 *  Behind Caddy the wanted address is in X-Forwarded-Uri (deploy/Caddyfile, forward_auth). */
export function requireLogin({ config, db }) {
  return (req, res, next) => {
    req.user = readSession(req, config, db);
    if (req.user) return next();
    if (req.accepts(["json", "html"]) === "html") {
      return res.redirect(`/login/?next=${encodeURIComponent(req.get("X-Forwarded-Uri") || req.originalUrl)}`);
    }
    throw new AppError(401, "login_required", "Please log in first.");
  };
}

/** Other websites must not trigger logins or logouts in a visitor's browser. */
export function sameSiteOnly(req, res, next) {
  if (req.method !== "GET" && req.get("Sec-Fetch-Site") === "cross-site") {
    throw new AppError(403, "cross_site", "This request came from another website.");
  }
  next();
}
