// "Continue with Google" (OAuth code flow). Google checks the password; we only receive a signed profile.
import { createHash, randomBytes } from "node:crypto";

import { OAuth2Client } from "google-auth-library";

export function createGoogle({ clientId, clientSecret }, baseUrl) {
  const client = () => new OAuth2Client({ clientId, clientSecret, redirectUri: `${baseUrl}/auth/google/callback` });
  return {
    /** Address of Google's login page, plus the two secrets that prove the answer belongs to this browser. */
    start() {
      const state = randomBytes(24).toString("base64url");
      const verifier = randomBytes(48).toString("base64url");
      const url = client().generateAuthUrl({
        scope: ["openid", "email", "profile"],
        state,
        prompt: "select_account",
        code_challenge_method: "S256",
        code_challenge: createHash("sha256").update(verifier).digest("base64url"),
      });
      return { url, state, verifier };
    },
    /** Exchange the one-time code for the checked profile. */
    async profile(code, verifier) {
      const oauth = client();
      const { tokens } = await oauth.getToken({ code, codeVerifier: verifier });
      const ticket = await oauth.verifyIdToken({ idToken: tokens.id_token, audience: clientId });
      const { sub, email, email_verified: verified, name } = ticket.getPayload();
      return { googleId: sub, email, verified, name };
    },
  };
}
