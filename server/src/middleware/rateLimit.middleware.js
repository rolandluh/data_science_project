import { isIPv6 } from "node:net";

import { AppError } from "../errors.js";
import { TokenBucket } from "../tokenBucket.js";

/** One visitor = one IPv4 address, or one IPv6 /64 network (a single home connection owns billions of addresses). */
export function visitorKey(ip = "") {
  const plain = ip.replace(/^::ffff:(?=\d+\.)/i, "");
  if (!isIPv6(plain)) return plain;
  const [head, tail] = plain.split("::");
  const left = head ? head.split(":") : [];
  const right = tail ? tail.split(":") : [];
  const zeros = tail === undefined ? [] : Array(Math.max(0, 8 - left.length - right.length)).fill("0");
  return `${[...left, ...zeros, ...right].slice(0, 4).map((part) => part.replace(/^0+(?=.)/, "")).join(":")}::/64`;
}

export function rateLimit(limit) {
  const bucket = new TokenBucket(limit);
  return (req, res, next) => {
    const { allowed, remaining, retryAfter } = bucket.take(visitorKey(req.ip));
    res.set({ "RateLimit-Limit": String(limit.capacity), "RateLimit-Remaining": String(remaining) });
    if (allowed) return next();
    throw new AppError(429, "too_many_requests", `Too many attempts. Please try again in ${retryAfter} seconds.`,
      { "Retry-After": String(retryAfter) });
  };
}
