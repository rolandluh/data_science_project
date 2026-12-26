// The login session: a signed token (JSON Web Token) in a cookie that JavaScript cannot read.
import jwt from "jsonwebtoken";

const COOKIE = "ev_session";
const HOURS = 8;
const ALGORITHM = "HS256";

export function sign(payload, config, audience, seconds) {
  return jwt.sign(payload, config.jwtSecret, { algorithm: ALGORITHM, audience, expiresIn: seconds });
}

/** The content of a valid token, or null (expired, changed, or made for another purpose). */
export function verify(token, config, audience) {
  try {
    return jwt.verify(token, config.jwtSecret, { algorithms: [ALGORITHM], audience });
  } catch {
    return null;
  }
}

export function readCookie(req, name) {
  for (const part of (req.headers.cookie ?? "").split(";")) {
    const at = part.indexOf("=");
    if (part.slice(0, at).trim() === name) return part.slice(at + 1).trim();
  }
  return null;
}

export function cookieOptions(config, path = "/") {
  return { httpOnly: true, sameSite: "lax", secure: config.secureCookies, path };
}

export function startSession(res, config, user) {
  res.locals.userId = user?.id; // for the request log
  const payload = user ? { sub: String(user.id), version: user.token_version } : { guest: true };
  res.cookie(COOKIE, sign(payload, config, "session", HOURS * 3600), { ...cookieOptions(config), maxAge: HOURS * 3600 * 1000 });
}

export function endSession(res, config) {
  res.clearCookie(COOKIE, cookieOptions(config));
}

/** { id, name, guest, hasPassword } of the current visitor, or null. */
export function readSession(req, config, db) {
  const token = readCookie(req, COOKIE);
  const session = token && verify(token, config, "session");
  if (!session) return null;
  if (session.guest) return { id: null, name: "Guest", guest: true, hasPassword: false };
  const user = db.userById(Number(session.sub));
  if (!user || user.token_version !== session.version) return null;
  return { id: user.id, name: user.name, guest: false, hasPassword: Boolean(user.password_hash) };
}
