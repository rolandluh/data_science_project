"""Build docs/security/login_server.pdf: summary of the login server, its structure and its tests.

Usage (from the project root):  uv run --with reportlab python docs/make_login_pdf.py
The rate limit numbers follow server/src/limits.js; change both together.
"""
from pathlib import Path

from make_deployment_pdf import BODY, H1, H2, SMALL, WIDTH, bullets, code, p, table
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, SimpleDocTemplate, Spacer

OUT = Path(__file__).resolve().parent / "security" / "login_server.pdf"


def section(title, *parts):
    return KeepTogether([p(title, H2), *parts, Spacer(1, 6)])


def share(*parts):
    return [WIDTH * x / sum(parts) for x in parts]


story = [
    p("Login server: summary of the changes", H1),
    p("EV charging site recommender, branch feature/go-live-protection, 26 December 2026.", SMALL),
    p("The pages now need a login: an account with email and password, Google, or the guest button. "
      "The Python model code did not change.", BODY),
    section("What is new and why", table([
        ["New", "Why"],
        ["Create account, log in, log out, guest", "People get their own account; guests can look without one"],
        ["Welcome card after the login", "The first thing people see: \"Good morning, Ada! How are you doing? Welcome!\", with a button that starts the guide"],
        ["bcryptjs", "Passwords are saved only as a hash (a scrambled form that cannot be turned back)"],
        ["jsonwebtoken", "A signed login ticket, valid for 8 hours, in a cookie that scripts cannot read"],
        ["Email confirmation", "A link in an email proves that the address belongs to the person (needs a mailbox)"],
        ["Google login", "Google checks the password; we only receive name and email"],
        ["Token bucket (rate limit)", "Makes password guessing slow; pages, results and error reports are limited too"],
        ["Forgot password", "A link in an email, works once, for 1 hour (needs a mailbox)"],
        ["Delete my account, privacy page", "People can remove their data and see what is saved"],
        ["Daily backup of the accounts", "Kept for 14 days on the hosted server"],
        ["Browser rules (Content-Security-Policy)", "The browser blocks foreign code on the pages"],
        ["Server hardening", "Login to the server only with a key, security updates install themselves"],
        ["Arcjet", "Blocks bots and common attacks on the login"],
        ["Global error handling", "Every error has the same format; details stay in the server log"],
        ["healthchecks.io", "Sends an email when the login server stops"],
        ["ESLint, tests, pull request checks", "Find mistakes before the site is updated"],
        ["Docker and Caddy settings", "The hosted site uses the same login"],
    ], share(35, 65))),
    section("Where to see the server health and the accounts", table([
        ["What", "Where"],
        ["Health on this computer", "http://localhost:3000/health while the server runs. \"ok\" = server and database work; \"database error\" = the database fails; no answer = the server is off"],
        ["Health of the hosted site", "https://&lt;your domain&gt;/health, or docker compose ps on the server"],
        ["Email when the server stops", "healthchecks.io, connected on 26 December 2026. The check needs period 5 minutes, grace time 10 minutes"],
        ["Errors", "The window in which npm start runs; hosted: docker compose logs auth"],
        ["Accounts, who used Google", "npm run accounts in the folder server: name, email, Google or password (never shows passwords)"],
        ["Where requests come from", "Lines with login_request in the window of npm start: action, result, shortened internet address, browser. Not saved in the database"],
    ], share(27, 73))),
    section("Token bucket numbers", table([
        ["Used for", "At once (capacity)", "New tries (refill rate)", "Every (refill interval)"],
        ["Log in, create account, new password, delete account", "10", "5", "60 seconds"],
        ["All login actions together", "60", "30", "60 seconds"],
        ["Emails to one address", "3", "1", "600 seconds"],
        ["Pages and map data", "2000", "1000", "60 seconds"],
        ["Results from the database", "120", "60", "60 seconds"],
        ["Error reports", "60", "30", "60 seconds"],
    ], share(37, 21, 22, 20)), p("The numbers are our assumption, not measured. Details: docs/security/bot-protection.md", SMALL)),
    section("The way of one login request",
            code("request -> same website? -> rate limit -> Arcjet -> route (check input, check password) -> answer\n"
                 "                 any error on the way -> error.middleware.js -> one clear message")),
    section("Structure: what is inside", table([
        ["Part", "Inside?", "Where, or why not"],
        ["Routes", "Yes", "server/src/routes/: auth.routes.js (login), pages.routes.js (pages and data)"],
        ["Middleware", "Yes", "server/src/middleware/: login check, errors, rate limit, Arcjet"],
        ["Controllers", "No", "The logic is directly in the routes. Not needed at this size: auth.routes.js has about 200 lines"],
        ["User database code", "Yes", "server/src/db.js"],
        ["Input checks", "Yes", "server/src/validate.js"],
    ], share(20, 11, 69))),
    section("Tests: what is inside", p("41 tests, all passed. They run 94.3 % of the lines of the server code."), table([
        ["Test", "Inside?", "What it checks"],
        ["User", "Yes", "Create account, bad input, email already used, delete account, new password"],
        ["Backup", "Yes", "One copy per day, old ones deleted, a copy opens again"],
        ["Login", "Yes", "Log in, log out, wrong password, guest, email link, expired and faked tickets"],
        ["Google login", "Partly", "Our part, with a stand-in for Google. Not the real Google service"],
        ["Middleware", "Yes", "Login check, rate limit, error format, Arcjet answers (stand-in)"],
        ["Routes and files", "Yes", "Pages need a login; model files and settings are never sent"],
        ["Settings, health, monitoring", "Yes", "Wrong settings stop the start; success and failure are reported"],
        ["Controllers", "No", "There are none; the tests call the real routes instead"],
        ["Pages in the browser", "No", "Looked at by hand, not automatic"],
    ], share(25, 11, 64))),
    section("Do we need more?", table([
        ["Idea", "Needed?", "Reason"],
        ["Tests for the small gaps", "Useful, small", "Failed Google login, error reports from the pages"],
        ["Automatic browser test", "Useful", "Would catch a broken login page or log-out button"],
        ["One test file per topic", "Optional", "Easier to find; does not test more"],
        ["Controllers folder", "Not now", "Makes sense when many more routes come"],
    ], share(27, 23, 50))),
    section("Not tested yet and open steps", *bullets([
        "Real Google login and real emails need your own free keys (docs/security/setup.md). Arcjet and healthchecks.io answered with real keys; an alert email was not seen yet.",
        "Docker is not installed on this computer. The pull request check builds and starts the login server.",
        "Log out did not react once during the check by hand and then worked twice. The cause is not known.",
        "The hosted site needs a domain with HTTPS before people create accounts.",
        "The server hardening was tested with stand-ins, not on a real server.",
    ])),
]

if __name__ == "__main__":
    SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.7 * cm, bottomMargin=1.7 * cm,
                      title="Login server: summary of the changes").build(story)
    print(f"wrote {OUT}")
