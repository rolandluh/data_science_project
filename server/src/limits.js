// The numbers of the rate limits and bot rules, explained in docs/security/bot-protection.md. Change them here only.
// Token bucket: a visitor may use `capacity` requests at once; `refillRate` new ones arrive every `interval` seconds.
export const LIMITS = {
  // Login and register: password guessing has to be slow
  password: { capacity: 10, refillRate: 5, interval: 60 },
  // All login actions together (also guest and Google). Large enough for a class behind one university address
  auth: { capacity: 60, refillRate: 30, interval: 60 },
  // Confirmation emails to one address, whoever asks: nobody can flood a mailbox through us
  mail: { capacity: 3, refillRate: 1, interval: 600 },
};

// Bots that may pass; every other detected bot is blocked by Arcjet
export const ALLOWED_BOTS = ["CATEGORY:SEARCH_ENGINE", "CATEGORY:MONITOR"];
