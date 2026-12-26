// Greeting after the login and the "Log out" button. Needs the login server (server/); with src/serve.py nothing shows.
import { toast } from "./status.js";

export async function initAccount() {
  const params = new URLSearchParams(location.search);
  const justLoggedIn = params.has("welcome");
  if (justLoggedIn) {
    params.delete("welcome"); // greet once, not again at every reload
    const query = params.toString();
    history.replaceState(null, "", location.pathname + (query ? `?${query}` : "") + location.hash);
  }

  let user;
  try {
    const response = await fetch("/auth/me");
    if (!response.ok) return;
    user = await response.json();
  } catch {
    return; // no login server
  }

  if (justLoggedIn) toast(`Hello${user.guest ? "" : ` ${user.name}`}, how are you doing? Welcome!`, "info");
  const button = document.getElementById("logout");
  button.textContent = user.guest ? "Log in" : "Log out";
  button.title = user.guest ? "You are here as a guest" : `Logged in as ${user.name}`;
  button.hidden = false;
  button.addEventListener("click", async () => {
    try {
      const response = await fetch("/auth/logout", { method: "POST" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      location.href = "/login/";
    } catch {
      toast("Logging out did not work. Please try again.");
    }
  });
}
