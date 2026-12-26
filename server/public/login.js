const byId = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const next = params.get("next") ? `?next=${encodeURIComponent(params.get("next"))}` : ""; // checked by the server
// From the link in the confirmation email. After "#", so it never reaches a server log
const confirm = new URLSearchParams(location.hash.slice(1)).get("confirm");
addEventListener("hashchange", () => location.reload()); // the link was opened in a tab that already shows this page
let registering = false;

function showMessage(message, good = false) {
  byId("message").classList.toggle("good", good);
  byId("message").textContent = message;
  byId("message").hidden = !message;
}

async function send(action, body) {
  showMessage("");
  const buttons = document.querySelectorAll("button");
  buttons.forEach((button) => { button.disabled = true; });
  try {
    const response = await fetch(`/auth/${action}${next}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const answer = await response.json();
    if (answer.next) location.replace(answer.next);
    else if (response.ok) showMessage(answer.message, true);
    else showMessage(answer.error.message);
  } catch {
    showMessage("The server does not answer. Please try again.");
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

byId("form").addEventListener("submit", (event) => {
  event.preventDefault();
  send(registering ? "register" : "login", { ...Object.fromEntries(new FormData(event.target)), ...(confirm && { confirm }) });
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
  showMessage("");
  byId(registering ? "name" : "email").focus();
});

if (confirm) showMessage("Log in with your password to confirm your email.", true);
if (params.get("error") === "google") showMessage("The Google login did not work. Please try again.");

try {
  const { google } = await (await fetch("/auth/options")).json();
  byId("google").href += next;
  byId("google").hidden = !google;
} catch {
  // the Google button stays hidden; the other ways to log in show their own errors
}
