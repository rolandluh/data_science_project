// Greeting after the login and the "Log out" button. Needs the login server (server/); with src/serve.py nothing shows.
import { toast } from "./status.js";
import { storage } from "./util.js";

function greeting(name) {
  const hour = new Date().getHours();
  const time = hour < 5 || hour >= 18 ? "Good evening" : hour < 12 ? "Good morning" : "Good afternoon";
  return name ? `${time}, ${name}!` : `${time}!`;
}

/** Start the guide; its button appears only once the map data is loaded. */
function openGuide() {
  const button = document.getElementById("tour-start");
  if (!button.hidden) return button.click();
  const observer = new MutationObserver(() => {
    observer.disconnect();
    setTimeout(() => button.click()); // after the rest of the page start
  });
  observer.observe(button, { attributes: true, attributeFilter: ["hidden"] });
}

function welcome(user) {
  const dialog = document.getElementById("welcome");
  document.getElementById("welcome-title").textContent = greeting(user.guest ? "" : user.name);
  dialog.addEventListener("close", () => {
    if (dialog.returnValue === "guide") openGuide();
  }, { once: true });
  dialog.showModal();
}

/** Returns { name, guest, hasPassword }, or null without login server. */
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
    if (!response.ok) return null;
    user = await response.json();
  } catch {
    return null; // no login server
  }

  if (justLoggedIn) welcome(user);
  document.getElementById("account-link").hidden = user.guest;
  document.getElementById("account-links").hidden = false;
  const button = document.getElementById("logout");
  button.textContent = user.guest ? "Log in" : "Log out";
  button.title = user.guest ? "You are here as a guest" : `Logged in as ${user.name}`;
  button.hidden = false;
  button.addEventListener("click", async () => {
    try {
      const response = await fetch("/auth/logout", { method: "POST" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      if (!user.guest) storage.remove("chat"); // the next person at this computer must not read the chat (js/chat.js)
      location.href = "/login/";
    } catch {
      toast("Logging out did not work. Please try again.");
    }
  });
  return user;
}
