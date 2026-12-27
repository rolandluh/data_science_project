// Checks of everything a visitor can send.
import { AppError } from "./errors.js";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const MIN_PASSWORD = 10;
const MAX_PASSWORD_BYTES = 72; // bcrypt ignores everything after 72 bytes
const HOME = "/app/?welcome=1";

const text = (value) => (typeof value === "string" ? value : "");
const invalid = (message) => new AppError(400, "invalid_input", message);

export function loginInput(body) {
  const email = text(body?.email).trim().toLowerCase();
  const password = text(body?.password);
  if (!email || !password) throw invalid("Please enter email and password.");
  return { email, password };
}

export function registerInput(body) {
  const { email, password } = loginInput(body);
  const name = text(body.name).trim();
  if (!name || name.length > 60) throw invalid("Please enter a name with at most 60 characters.");
  return { email: emailInput({ email }), name, password: newPassword(password) };
}

export function emailInput(body) {
  const email = text(body?.email).trim().toLowerCase();
  if (email.length > 254 || !EMAIL.test(email)) throw invalid("Please enter a valid email address.");
  return email;
}

export function newPassword(value) {
  const password = text(value);
  if (password.length < MIN_PASSWORD) throw invalid(`The password needs at least ${MIN_PASSWORD} characters.`);
  if (Buffer.byteLength(password) > MAX_PASSWORD_BYTES) throw invalid("The password is too long.");
  return password;
}

/** Where to go after the login: only a page of this website, never another one. */
export function safeNext(next) {
  const base = "http://site.invalid";
  if (typeof next !== "string" || !URL.canParse(next, base)) return HOME;
  const url = new URL(next, base);
  if (url.origin !== base || !/^\/(app|explorer|mockup)\//.test(url.pathname)) return HOME;
  if (url.pathname.startsWith("/app/")) url.searchParams.set("welcome", "1");
  return url.pathname + url.search;
}
