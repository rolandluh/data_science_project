// Sends the links to confirm an email or choose a new password through a normal mailbox (default: Gmail with an app password).
import nodemailer from "nodemailer";

export function confirmationMail(link) {
  return {
    subject: "Confirm your email - EV charging site recommender",
    text: `Hello,\n\nplease open this link and log in with your password to confirm your email:\n\n${link}\n\n` +
      "The link works for 24 hours. If you did not create this account, ignore this email.\n",
    html: `<p>Hello,</p><p>please click the link and log in with your password to confirm your email:</p>
<p><a href="${link}">Confirm my email</a></p>
<p>The link works for 24 hours. If you did not create this account, ignore this email.</p>`,
  };
}

export function resetMail(link) {
  return {
    subject: "Choose a new password - EV charging site recommender",
    text: `Hello,\n\nplease open this link to choose a new password:\n\n${link}\n\n` +
      "The link works once, for 1 hour. If you did not ask for it, ignore this email; your password stays the same.\n",
    html: `<p>Hello,</p><p>please click the link to choose a new password:</p>
<p><a href="${link}">Choose a new password</a></p>
<p>The link works once, for 1 hour. If you did not ask for it, ignore this email; your password stays the same.</p>`,
  };
}

export function createMailer({ host, user, password }) {
  const transport = nodemailer.createTransport({
    host,
    port: 587, // many hosting companies block 465
    requireTLS: true,
    auth: { user, pass: password },
    connectionTimeout: 10_000,
    greetingTimeout: 10_000,
    socketTimeout: 15_000,
  });
  const send = (to, mail) =>
    transport.sendMail({ from: { name: "EV charging site recommender", address: user }, to: { name: "", address: to }, ...mail });
  return {
    sendConfirmation: (to, link) => send(to, confirmationMail(link)),
    sendReset: (to, link) => send(to, resetMail(link)),
    /** Rejects if the mailbox refuses the login. */
    check: () => transport.verify(),
  };
}
