import bcrypt from "bcryptjs";
import express, { Router } from "express";

import { AppError } from "../errors.js";
import { LIMITS } from "../limits.js";
import { log } from "../log.js";
import { requireLogin, sameSiteOnly } from "../middleware/auth.middleware.js";
import { rateLimit } from "../middleware/rateLimit.middleware.js";
import { requestLog } from "../middleware/requestLog.middleware.js";
import { cookieOptions, endSession, readCookie, sign, startSession, verify } from "../session.js";
import { TokenBucket } from "../tokenBucket.js";
import { loginInput, registerInput, safeNext } from "../validate.js";

const HASH_ROUNDS = 10; // about 0.15 s per login; one more round doubles the time
const NO_ACCOUNT_HASH = bcrypt.hashSync("no such account", HASH_ROUNDS);
const CONFIRM_SECONDS = 24 * 3600;
const GOOGLE_COOKIE = "ev_google";
const GOOGLE_PATH = "/auth/google";
const GOOGLE_SECONDS = 600;

export function authRoutes({ config, db, google, mailer, protect }) {
  const router = Router();
  const login = requireLogin({ config, db });
  const authLimit = rateLimit(LIMITS.auth);
  const passwordLimit = rateLimit(LIMITS.password);
  const json = express.json({ limit: "5kb" });
  const mailBucket = new TokenBucket(LIMITS.mail);

  function limitMail(email) {
    const { allowed, retryAfter } = mailBucket.take(email);
    if (!allowed) {
      throw new AppError(429, "too_many_emails", `We already sent several emails to this address. Try again in ${Math.ceil(retryAfter / 60)} minutes.`,
        { "Retry-After": String(retryAfter) });
    }
  }

  // The link only opens the login page; the password finishes it. So neither a mail scanner that opens links nor the
  // owner of an address that a stranger registered can confirm an account by accident.
  async function sendLink(user) {
    const token = sign({ sub: String(user.id), version: user.token_version }, config, "confirm", CONFIRM_SECONDS);
    try {
      await mailer.sendConfirmation(user.email, `${config.baseUrl}/login/#confirm=${token}`);
    } catch (error) {
      log("error", "mail_failed", { userId: user.id, code: error.code });
      throw new AppError(502, "mail_failed", "The confirmation email could not be sent. Please try again later.");
    }
    log("info", "mail_sent", { userId: user.id });
  }

  function isConfirmedBy(token, user) {
    const link = typeof token === "string" && verify(token, config, "confirm");
    return Boolean(link) && Number(link.sub) === user.id && link.version === user.token_version;
  }

  router.use((req, res, next) => {
    res.set("Cache-Control", "no-store");
    next();
  }, requestLog, sameSiteOnly);

  // Asked for every file or page, so without rate limit and Arcjet
  router.get("/check", login, (req, res) => res.sendStatus(204));
  router.get("/me", login, (req, res) => res.json(req.user));
  router.get("/options", (req, res) => res.json({ google: Boolean(google) }));

  router.post("/register", authLimit, passwordLimit, protect, json, async (req, res) => {
    const { email, name, password } = registerInput(req.body);
    if (mailer) limitMail(email);
    const account = { email, name, passwordHash: await bcrypt.hash(password, HASH_ROUNDS) };
    const user = db.createUser(account) ?? (mailer ? db.replaceUnconfirmed(account) : undefined);
    if (!user) throw new AppError(409, "email_taken", "This email already has an account. Log in, or use Google.");
    log("info", "registered", { userId: user.id });
    if (mailer) {
      await sendLink(user);
      return res.status(202).json({ message: "Almost done: we sent you an email. Click the link in it to confirm your address." });
    }
    startSession(res, config, user);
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
    if (mailer && !user.email_verified) {
      if (!isConfirmedBy(req.body.confirm, user)) {
        limitMail(email);
        await sendLink(user);
        throw new AppError(403, "email_not_confirmed", "Please confirm your email first. We sent you a new link.");
      }
      db.confirmEmail(user.id);
      log("info", "email_confirmed", { userId: user.id });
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
