const byId = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const next = params.get("next") ? `?next=${encodeURIComponent(params.get("next"))}` : ""; // checked by the server
let registering = false;

function showError(message) {
  byId("message").textContent = message;
  byId("message").hidden = !message;
}

async function send(action, body) {
  showError("");
  const buttons = document.querySelectorAll("button");
  buttons.forEach((button) => { button.disabled = true; });
  try {
    const response = await fetch(`/auth/${action}${next}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const answer = await response.json();
    if (response.ok) location.replace(answer.next);
    else showError(answer.error.message);
  } catch {
    showError("The server does not answer. Please try again.");
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

byId("form").addEventListener("submit", (event) => {
  event.preventDefault();
  send(registering ? "register" : "login", Object.fromEntries(new FormData(event.target)));
});

byId("guest").addEventListener("click", () => send("guest", {}));

byId("switch").addEventListener("click", () => {
  registering = !registering;
  const title = registering ? "Create account" : "Log in";
  byId("title").textContent = title;
  byId("submit").textContent = title;
  byId("name-row").hidden = !registering;
  byId("password-hint").hidden = !registering;
  byId("password").autocomplete = registering ? "new-password" : "current-password";
  byId("switch-text").textContent = registering ? "Already have an account?" : "No account yet?";
  byId("switch").textContent = registering ? "Log in" : "Create one";
  showError("");
  byId(registering ? "name" : "email").focus();
});

if (params.get("error") === "google") showError("The Google login did not work. Please try again.");

try {
  const { google } = await (await fetch("/auth/options")).json();
  byId("google").href += next;
  byId("google").hidden = !google;
} catch {
  // the Google button stays hidden; the other ways to log in show their own errors
}
