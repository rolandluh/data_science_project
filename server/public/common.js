// Shared by the login page and the account page
export const byId = (id) => document.getElementById(id);

export function showMessage(message, good = false) {
  byId("message").classList.toggle("good", good);
  byId("message").textContent = message;
  byId("message").hidden = !message;
}

/** Sends a form to /auth/<action>, then opens the next page or shows the answer. */
export async function send(action, body) {
  showMessage("");
  const buttons = document.querySelectorAll("button");
  buttons.forEach((button) => { button.disabled = true; });
  try {
    const response = await fetch(`/auth/${action}`, {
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
