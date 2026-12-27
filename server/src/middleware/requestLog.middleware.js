// Shows every login attempt (how, from where) in the server log. Nothing of it is saved in the database.
import { isIPv6 } from "node:net";

import { log } from "../log.js";
import { visitorKey } from "./rateLimit.middleware.js";

const ACTIONS = {
  "/login": "login", "/register": "register", "/guest": "guest", "/google/callback": "google",
  "/forgot": "forgot", "/reset": "reset", "/delete": "delete",
};
const BROWSERS = [["Edg", "Edge"], ["OPR/", "Opera"], ["Firefox/", "Firefox"], ["Chrome/", "Chrome"], ["Safari/", "Safari"]];
const DEVICES = [["iPhone", "iPhone"], ["iPad", "iPad"], ["Android", "Android"], ["Windows", "Windows"], ["Mac OS", "Mac"], ["Linux", "Linux"]];

/** The network of a visitor, not the exact address: enough to see where a request came from. */
export function networkOf(ip = "") {
  if (ip === "::1") return "this computer";
  const key = visitorKey(ip);
  if (isIPv6(ip) && key.endsWith("::/64")) return `${key.split(":").slice(0, 3).join(":")}::/48`;
  return key.replace(/\.\d+$/, ".x");
}

export function browserName(agent = "") {
  const find = (list) => list.find(([mark]) => agent.includes(mark))?.[1];
  return [find(BROWSERS), find(DEVICES)].filter(Boolean).join(", ") || agent.slice(0, 40) || "unknown";
}

export function requestLog(req, res, next) {
  const action = ACTIONS[req.path];
  if (action) {
    const from = networkOf(req.ip);
    res.on("finish", () => {
      // Google logins always answer with a redirect, so success is whether a session started
      const ok = action === "google" ? Boolean(res.locals.userId) : res.statusCode < 400;
      log("info", "login_request", { action, ok, status: res.statusCode, userId: res.locals.userId, from, browser: browserName(req.headers["user-agent"]) });
    });
  }
  next();
}
