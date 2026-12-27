const contact = document.getElementById("contact");
const missing = "The contact is not filled in yet.";
try {
  const options = await (await fetch("/auth/options")).json();
  contact.textContent = options.contact || missing;
} catch {
  contact.textContent = missing;
}
