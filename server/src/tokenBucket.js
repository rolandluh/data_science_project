// Token bucket in memory. It always runs, also without an Arcjet key or when Arcjet cannot be reached.
export class TokenBucket {
  #buckets = new Map();
  #now;

  constructor({ capacity, refillRate, interval }, now = Date.now) {
    this.capacity = capacity;
    this.refillRate = refillRate;
    this.intervalMs = interval * 1000;
    this.#now = now;
  }

  /** Take one token. Returns { allowed, remaining, retryAfter } (seconds until the next refill). */
  take(key) {
    const now = this.#now();
    if (this.#buckets.size > 10_000) this.#removeFull(now);
    const bucket = this.#refilled(this.#buckets.get(key), now);
    const allowed = bucket.tokens > 0;
    if (allowed) bucket.tokens -= 1;
    this.#buckets.set(key, bucket);
    return { allowed, remaining: bucket.tokens, retryAfter: Math.ceil((bucket.since + this.intervalMs - now) / 1000) };
  }

  #refilled(bucket, now) {
    if (!bucket) return { tokens: this.capacity, since: now };
    const intervals = Math.floor((now - bucket.since) / this.intervalMs);
    return {
      tokens: Math.min(this.capacity, bucket.tokens + intervals * this.refillRate),
      since: bucket.since + intervals * this.intervalMs,
    };
  }

  // A full bucket is the same as no bucket, so dropping it changes nothing and keeps the memory small
  #removeFull(now) {
    for (const [key, bucket] of this.#buckets) {
      if (this.#refilled(bucket, now).tokens >= this.capacity) this.#buckets.delete(key);
    }
  }
}
