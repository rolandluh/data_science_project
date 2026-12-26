import bcrypt from "bcryptjs";
import express, { Router } from "express";

import { AppError } from "../errors.js";
import { LIMITS } from "../limits.js";
import { log } from "../log.js";
import { requireLogin, sameSiteOnly } from "../middleware/auth.middleware.js";
import { rateLimit } from "../middleware/rateLimit.middleware.js";
import { cookieOptions, endSession, readCookie, sign, startSession, verify } from "../session.js";
import { loginInput, registerInput, safeNext } from "../validate.js";

const HASH_ROUNDS = 10; // about 0.15 s per login; one more round doubles the time
const NO_ACCOUNT_HASH = bcrypt.hashSync("no such account", HASH_ROUNDS);
const GOOGLE_COOKIE = "ev_google";
const GOOGLE_PATH = "/auth/google";
const GOOGLE_SECONDS = 600;

export function authRoutes({ config, db, google, protect }) {
  const router = Router();
  const login = requireLogin({ config, db });
  const authLimit = rateLimit(LIMITS.auth);
  const passwordLimit = rateLimit(LIMITS.password);
  const json = express.json({ limit: "5kb" });
  router.use((req, res, next) => {
    res.set("Cache-Control", "no-store");
    next();
  }, sameSiteOnly);

  // Asked for every file or page, so without rate limit and Arcjet
  router.get("/check", login, (req, res) => res.sendStatus(204));
  router.get("/me", login, (req, res) => res.json(req.user));
  router.get("/options", (req, res) => res.json({ google: Boolean(google) }));

  router.post("/register", authLimit, passwordLimit, protect, json, async (req, res) => {
    const { email, name, password } = registerInput(req.body);
    const user = db.createUser({ email, name, passwordHash: await bcrypt.hash(password, HASH_ROUNDS) });
    if (!user) throw new AppError(409, "email_taken", "This email already has an account. Log in, or use Google.");
    startSession(res, config, user);
    log("info", "registered", { userId: user.id });
    res.status(201).json({ next: safeNext(req.query.next) });
  });

  router.post("/login", authLimit, passwordLimit, protect, json, async (req, res) => {
    const { email, password } = loginInput(req.body);
    const user = db.userByEmail(email);
    // Always compare, so the answer time does not tell whether the account exists
    const correct = await bcrypt.compare(password, user?.password_hash ?? NO_ACCOUNT_HASH);
    if (!correct || !user?.password_hash) {
      log("warn", "login_failed");
      throw new AppError(401, "wrong_login", "Email or password is wrong.");
    }
    startSession(res, config, user);
    log("info", "login", { userId: user.id });
    res.json({ next: safeNext(req.query.next) });
  });

  router.post("/guest", authLimit, protect, (req, res) => {
    startSession(res, config, null);
    res.json({ next: safeNext(req.query.next) });
  });

  router.post("/logout", (req, res) => {
    endSession(res, config);
    res.sendStatus(204);
  });

  if (google) {
    router.get("/google", authLimit, protect, (req, res) => {
      const { url, state, verifier } = google.start();
      const token = sign({ state, verifier, next: safeNext(req.query.next) }, config, "google", GOOGLE_SECONDS);
      res.cookie(GOOGLE_COOKIE, token, { ...cookieOptions(config, GOOGLE_PATH), maxAge: GOOGLE_SECONDS * 1000 });
      res.redirect(url);
    });

    // No Arcjet here: the address contains Google's one-time code, which stays between Google and us
    router.get("/google/callback", authLimit, async (req, res) => {
      const token = readCookie(req, GOOGLE_COOKIE);
      const started = token && verify(token, config, "google");
      res.clearCookie(GOOGLE_COOKIE, cookieOptions(config, GOOGLE_PATH));
      const { code, state } = req.query;
      if (!started || typeof code !== "string" || state !== started.state) return res.redirect("/login/?error=google");
      let profile;
      try {
        profile = await google.profile(code, started.verifier);
      } catch (error) {
        log("error", "google_failed", { message: error.message });
        return res.redirect("/login/?error=google");
      }
      if (!profile.verified || !profile.email) return res.redirect("/login/?error=google");
      const email = profile.email.toLowerCase();
      const user = db.googleUser({ googleId: profile.googleId, email, name: (profile.name || email.split("@")[0]).slice(0, 60) });
      if (!user) return res.redirect("/login/?error=google");
      startSession(res, config, user);
      log("info", "login_google", { userId: user.id });
      res.redirect(started.next);
    });
  }
  return router;
}
