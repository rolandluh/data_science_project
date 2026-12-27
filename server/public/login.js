import { byId, send, showMessage } from "./common.js";

const params = new URLSearchParams(location.search);
const next = params.get("next") ? `?next=${encodeURIComponent(params.get("next"))}` : ""; // checked by the server
// From the link in an email. After "#", so it never reaches a server log
const link = new URLSearchParams(location.hash.slice(1));
const confirm = link.get("confirm");
const token = link.get("reset");
addEventListener("hashchange", () => location.reload()); // the link was opened in a tab that already shows this page

const VIEWS = {
  login: { title: "Log in", fields: ["email", "password"], text: "No account yet?", button: "Create one", other: "register" },
  register: { title: "Create account", fields: ["name", "email", "password"], text: "Already have an account?", button: "Log in", other: "login" },
  forgot: { title: "Forgot password", submit: "Send me a link", fields: ["email"], text: "Remember it?", button: "Log in", other: "login" },
  reset: { title: "New password", submit: "Save password", fields: ["password"], text: "Link too old?", button: "Send a new one", other: "forgot" },
};
let view;
let resetByEmail = false;

function show(name) {
  view = name;
  const { title, submit = title, fields, text, button } = VIEWS[name];
  const choosing = name === "register" || name === "reset";
  byId("title").textContent = title;
  byId("submit").textContent = submit;
  for (const field of ["name", "email", "password"]) byId(`${field}-row`).hidden = !fields.includes(field);
  byId("password-hint").hidden = !choosing;
  byId("repeat-row").hidden = !choosing;
  byId("repeat").value = "";
  byId("password").autocomplete = choosing ? "new-password" : "current-password";
  byId("switch-text").textContent = text;
  byId("switch").textContent = button;
  byId("forgot").hidden = name !== "login" || !resetByEmail;
}

function change(name) {
  show(name);
  showMessage("");
  byId(VIEWS[name].fields[0]).focus();
}

byId("form").addEventListener("submit", (event) => {
  event.preventDefault();
  // A new password is typed twice, so a typing mistake does not lock the person out
  if (!byId("repeat-row").hidden && byId("repeat").value !== byId("password").value) {
    showMessage("The two passwords are not the same.");
    byId("repeat").focus();
    return;
  }
  const values = Object.fromEntries(VIEWS[view].fields.map((field) => [field, byId(field).value]));
  if (view === "login" && confirm) values.confirm = confirm;
  if (view === "reset") values.token = token;
  send(view + next, values);
});
byId("guest").addEventListener("click", () => send(`guest${next}`, {}));
byId("switch").addEventListener("click", () => change(VIEWS[view].other));
byId("forgot").addEventListener("click", () => change("forgot"));

show(token ? "reset" : "login");
if (confirm) showMessage("Log in with your password to confirm your email.", true);
if (params.get("error") === "google") showMessage("The Google login did not work. Please try again.");
if (params.has("deleted")) showMessage("Your account was deleted.", true);

try {
  const options = await (await fetch("/auth/options")).json();
  byId("google").href += next;
  byId("google").hidden = !options.google;
  resetByEmail = options.reset;
  byId("forgot").hidden = view !== "login" || !resetByEmail;
} catch {
  // the Google button stays hidden; the other ways to log in show their own errors
}
