import { byId, send, showMessage } from "./common.js";

byId("form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!byId("sure").checked) return showMessage("Please tick the box first.");
  send("delete", { password: byId("password").value });
});

try {
  const response = await fetch("/auth/me");
  if (response.status === 401) location.replace("/login/");
  else if (!response.ok) throw new Error(`HTTP ${response.status}`);
  else {
    const user = await response.json();
    byId("who").textContent = user.guest ? "You are here as a guest. We saved no account for you." : `Logged in as ${user.name}`;
    byId("password-row").hidden = !user.hasPassword; // Google accounts have none
    byId("form").hidden = user.guest;
  }
} catch {
  byId("who").textContent = "";
  showMessage("The server does not answer. Please reload the page.");
}
