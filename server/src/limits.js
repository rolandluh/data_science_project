// The numbers of the rate limits and bot rules, explained in docs/security/bot-protection.md. Change them here only.
// Token bucket: a visitor may use `capacity` requests at once; `refillRate` new ones arrive every `interval` seconds.
export const LIMITS = {
  // Login, register, new password, delete account: password guessing has to be slow
  password: { capacity: 10, refillRate: 5, interval: 60 },
  // All login actions together (also guest and Google). Large enough for a class behind one university address
  auth: { capacity: 60, refillRate: 30, interval: 60 },
  // Emails to one address, whoever asks: nobody can flood a mailbox through us
  mail: { capacity: 3, refillRate: 1, interval: 600 },
  // Everything except /health. One visit of the map loads a few dozen files, and a whole class may share one address
  pages: { capacity: 2000, refillRate: 1000, interval: 60 },
  // Results from the database (/api/): each question costs database time
  api: { capacity: 120, refillRate: 60, interval: 60 },
  // Reading and saving the bookmarked sites (/auth/saved): the page waits a moment and sends several changes together
  saved: { capacity: 240, refillRate: 120, interval: 60 },
  // Error reports of the pages (/log-error), so nobody can fill the log
  errors: { capacity: 60, refillRate: 30, interval: 60 },
};

// Bots that may pass; every other detected bot is blocked by Arcjet
export const ALLOWED_BOTS = ["CATEGORY:SEARCH_ENGINE", "CATEGORY:MONITOR"];
