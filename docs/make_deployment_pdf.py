"""Build docs/deployment_workflow.pdf: what the deployment and the automatic data refresh do, with diagrams.

Usage (from the project root):  uv run --with reportlab python docs/make_deployment_pdf.py
The text follows docs/deployment.md; change both together.
"""
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

OUT = Path(__file__).resolve().parent / "deployment_workflow.pdf"

NAVY = colors.HexColor("#1F3A5F")
TEAL = colors.HexColor("#2A7F78")
BLUE_BG = colors.HexColor("#EAF1F8")
GREEN_BG = colors.HexColor("#E6F4EA")
RED_BG = colors.HexColor("#FBE9E7")
AMBER_BG = colors.HexColor("#FFF4E0")
GREY_BG = colors.HexColor("#F2F2F2")
GREY = colors.HexColor("#6B6B6B")
RED = colors.HexColor("#B3261E")
GREEN = colors.HexColor("#2E7D32")

styles = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=styles["Heading1"], textColor=NAVY, fontSize=17, spaceAfter=8)
H2 = ParagraphStyle("H2", parent=styles["Heading2"], textColor=NAVY, fontSize=12.5, spaceBefore=8, spaceAfter=4)
BODY = ParagraphStyle("Body", parent=styles["BodyText"], fontSize=9.4, leading=12.6, spaceAfter=4)
SMALL = ParagraphStyle("Small", parent=BODY, fontSize=8.3, leading=10.6)
CELL = ParagraphStyle("Cell", parent=BODY, fontSize=8.2, leading=10.2, spaceAfter=0)
CELL_B = ParagraphStyle("CellB", parent=CELL, fontName="Helvetica-Bold")
CODE = ParagraphStyle("Code", parent=BODY, fontName="Courier", fontSize=7.9, leading=10, backColor=GREY_BG,
                      borderPadding=4, spaceBefore=2, spaceAfter=6)
TITLE = ParagraphStyle("Title", parent=styles["Title"], textColor=NAVY, fontSize=24, leading=29, alignment=TA_CENTER)
SUB = ParagraphStyle("Sub", parent=BODY, fontSize=11, leading=15, alignment=TA_CENTER, textColor=GREY)
WIDTH = A4[0] - 4 * cm


def p(text, style=BODY):
    return Paragraph(text, style)


def bullets(items, style=BODY):
    return [Paragraph(f"&bull;&nbsp;&nbsp;{item}", ParagraphStyle("b", parent=style, leftIndent=10, firstLineIndent=-8))
            for item in items]


def code(text):
    return Paragraph(text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")
                     .replace("  ", "&nbsp;&nbsp;"), CODE)


def table(rows, widths, header=True, shade=None):
    data = [[Paragraph(str(c), CELL_B if header and r == 0 else CELL) for c in row] for r, row in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C8CFD8")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), BLUE_BG))
    for r, color in (shade or {}).items():
        style.append(("BACKGROUND", (0, r), (-1, r), color))
    t.setStyle(TableStyle(style))
    return t


# ---------------------------------------------------------------------------
# Diagram helpers
# ---------------------------------------------------------------------------


def box(d, x, y, w, h, lines, fill=BLUE_BG, stroke=NAVY, size=8, bold_first=True, color=colors.black):
    d.add(Rect(x, y, w, h, rx=5, ry=5, fillColor=fill, strokeColor=stroke, strokeWidth=0.9))
    lines = [lines] if isinstance(lines, str) else lines
    step = size + 2.2
    top = y + h / 2 + (len(lines) - 1) * step / 2 - size / 3
    for i, line in enumerate(lines):
        font = "Helvetica-Bold" if bold_first and i == 0 else "Helvetica"
        d.add(String(x + w / 2, top - i * step, line, fontName=font, fontSize=size if i == 0 else size - 0.6,
                     fillColor=color, textAnchor="middle"))


def arrow(d, x1, y1, x2, y2, color=NAVY, width=1.1, dash=None):
    d.add(Line(x1, y1, x2, y2, strokeColor=color, strokeWidth=width, strokeDashArray=dash))
    import math

    angle = math.atan2(y2 - y1, x2 - x1)
    size = 5.5
    left = (x2 - size * math.cos(angle - 0.4), y2 - size * math.sin(angle - 0.4))
    right = (x2 - size * math.cos(angle + 0.4), y2 - size * math.sin(angle + 0.4))
    d.add(Polygon([x2, y2, *left, *right], fillColor=color, strokeColor=color, strokeWidth=0.5))


def label(d, x, y, text, size=7, color=GREY, anchor="middle", bold=False):
    d.add(String(x, y, text, fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=size, fillColor=color,
                 textAnchor=anchor))


def architecture():
    d = Drawing(WIDTH, 335)
    W = WIDTH
    amber = colors.HexColor("#B26A00")
    box(d, 297 - 85, 296, 170, 32, ["Visitors (internet)", "browser: /app/  /explorer/  /mockup/"], fill=GREY_BG,
        stroke=GREY)
    box(d, 0, 150, 105, 92, ["Public data sources", "Bundesnetzagentur", "charging register", "MobiData BW parking",
                             "OpenStreetMap", "(Geofabrik, Overpass)"], fill=AMBER_BG, stroke=amber)
    # Server frame
    d.add(Rect(115, 8, W - 117, 274, rx=8, ry=8, fillColor=None, strokeColor=TEAL, strokeWidth=1.2,
               strokeDashArray=[4, 3]))
    label(d, 123, 270, "Server (virtual private server, Ubuntu + Docker Compose)", size=8, color=TEAL, anchor="start",
          bold=True)
    box(d, 212, 214, 170, 42, ["web (Caddy)", "ports 80 / 443, automatic HTTPS", "pages + data of 'current'"])
    # Containers
    box(d, 125, 128, 85, 46, ["db", "Postgres 17", "via SSH tunnel"])
    box(d, 222, 128, 100, 46, ["scheduler", "src/refresh.py", "every ~2 months"], fill=GREEN_BG, stroke=GREEN)
    box(d, 375, 128, 96, 46, ["api (Flask)", "src/api.py", "/api/, /log-error"])
    # Volumes and folders
    box(d, 125, 18, 85, 54, ["pgdata", "volume:", "database files"], fill=GREY_BG, stroke=GREY, size=7.5)
    box(d, 222, 18, 70, 54, ["./seed", "team data", "folder (first", "import)"], fill=GREY_BG, stroke=GREY, size=7.5)
    box(d, 300, 18, 68, 54, ["ev-data", "releases/", "current ->", "static-raw/"], fill=GREY_BG, stroke=GREY, size=7.5)
    box(d, 375, 18, 96, 54, ["ev-logs", "error.log", "refresh-<release>.log"], fill=GREY_BG, stroke=GREY, size=7.5)
    # Arrows
    arrow(d, 297, 296, 297, 257)
    arrow(d, 370, 214, 410, 175)
    label(d, 396, 200, "/api/, /log-error", anchor="start")
    arrow(d, 360, 214, 360, 73, color=GREY, dash=[3, 2])
    label(d, 364, 100, "reads 'current'", anchor="start", size=6.5)
    arrow(d, 105, 196, 240, 175, color=amber)
    label(d, 150, 196, "downloads", size=6.5, color=amber)
    arrow(d, 222, 151, 211, 151, color=GREEN)
    label(d, 216, 117, "replace tables (1 transaction)", size=6.5, color=GREEN)
    arrow(d, 310, 128, 310, 73, color=GREEN)
    label(d, 314, 104, "new release,", anchor="start", size=6.5, color=GREEN)
    label(d, 314, 95, "switch link", anchor="start", size=6.5, color=GREEN)
    arrow(d, 257, 72, 257, 127, color=GREY, dash=[3, 2])
    label(d, 253, 100, "import", anchor="end", size=6.5)
    arrow(d, 167, 128, 167, 73, color=GREY, dash=[3, 2])
    arrow(d, 423, 128, 423, 73, color=GREY, dash=[3, 2])
    return d


def refresh_flow():
    steps = [
        ("Scheduler looks at the clock every 15 minutes", "release online older than 61 days and it is 03:00-03:59?", GREY_BG, GREY),
        ("New release folder = copy of the release online", "releases/<date_time>.partial", BLUE_BG, NAVY),
        ("Find the newest charging register", "Bundesnetzagentur download page; kept if not newer", BLUE_BG, NAVY),
        ("Delete outputs of changing sources", "register, parking, OpenStreetMap layers, old predictions", BLUE_BG, NAVY),
        ("extract.py: download and rebuild", "only the deleted layers; static inputs from static-raw", BLUE_BG, NAVY),
        ("prepare.py: candidates and 500 m cells", "features from the new data; training table kept", BLUE_BG, NAVY),
        ("predict.py: score with the TRAINED model", "random forest and training data unchanged (fingerprints)", GREEN_BG, GREEN),
        ("optimize.py + app_data.py", "sizing, picks, browser files for the page", BLUE_BG, NAVY),
        ("release_checks.py: 8 checks", "files, versions, row counts, BW, predictions, model", AMBER_BG, colors.HexColor("#B26A00")),
        ("Database: load into ev_staging, swap", "old tables replaced in one transaction", BLUE_BG, NAVY),
        ("Switch the link 'current' to the new release", "the website shows the new data at once", GREEN_BG, GREEN),
        ("Clean up and report", "delete downloads, keep 2 releases, status.json, notify", BLUE_BG, NAVY),
    ]
    step_h, gap = 33, 12
    height = len(steps) * (step_h + gap) + 6
    d = Drawing(WIDTH, height)
    x, w = 10, 300
    ys = []
    for i, (title, sub, fill, stroke) in enumerate(steps):
        y = height - (i + 1) * (step_h + gap)
        ys.append(y)
        box(d, x, y, w, step_h, [f"{i + 1}. {title}", sub], fill=fill, stroke=stroke, size=8.3)
        if i:
            arrow(d, x + w / 2, ys[i - 1], x + w / 2, y + step_h)
    # Failure branch
    fx, fw = x + w + 40, WIDTH - (x + w + 40) - 2
    fy = ys[8] + 10
    box(d, fx, fy - 92, fw, 144, ["Anything fails?", "download, step, check,", "database, disk space", "",
                                  "-> new release deleted", "-> current release stays", "    online, untouched",
                                  "-> error.log, status, notify", "-> tried again next night", "",
                                  "Killed from outside (memory,", "reboot)? Cleaned up at the", "next check, marked", "'interrupted'"],
        fill=RED_BG, stroke=RED, size=8)
    for i in (4, 5, 6, 7, 8, 9):
        arrow(d, x + w, ys[i] + step_h / 2, fx, fy + 6, color=RED, width=0.7, dash=[3, 2])
    label(d, x + w + 6, ys[4] + step_h + 2, "on failure", color=RED, anchor="start", bold=True)
    # Not due
    label(d, x + w + 6, ys[0] + step_h / 2 - 2, "no -> sleep 15 min", anchor="start")
    return d


def release_folders():
    d = Drawing(WIDTH, 190)
    box(d, 0, 150, 150, 30, ["/data  (ev-data volume)"], fill=GREY_BG, stroke=GREY)
    items = [
        (118, "static-raw/", "hand-added and static inputs (KBA, income, Zensus, ...)", GREY_BG, GREY),
        (86, "releases/2026-12-14_0300/", "previous release, kept for rollback", BLUE_BG, NAVY),
        (54, "releases/2027-02-13_0300/", "data/processed, docs/results, release.json", GREEN_BG, GREEN),
        (22, "current  ->  releases/2027-02-13_0300", "the web server serves this link", GREEN_BG, GREEN),
    ]
    for y, name, sub, fill, stroke in items:
        box(d, 60, y, 250, 26, [name, sub], fill=fill, stroke=stroke, size=7.8)
        d.add(Line(30, y + 13, 60, y + 13, strokeColor=GREY, strokeWidth=0.8))
    d.add(Line(30, 150, 30, 35, strokeColor=GREY, strokeWidth=0.8))
    box(d, 345, 96, WIDTH - 347, 84, ["refresh-status.json", "last attempt, result, message", "",
                                       "public/status.json", "-> https://<site>/status.json", "release, data dates,",
                                       "next refresh (no paths)"], fill=GREY_BG, stroke=GREY, size=7.6)
    box(d, 345, 22, WIDTH - 347, 60, ["release.json (per release)", "register date, step times,",
                                       "check results, package versions,", "SHA-256 of model + training data"],
        fill=BLUE_BG, stroke=NAVY, size=7.6)
    return d


def timeline():
    d = Drawing(WIDTH, 80)
    y = 40
    d.add(Line(10, y, WIDTH - 10, y, strokeColor=NAVY, strokeWidth=1.5))
    events = [("Dec 2026", "import of team data", "release 1", GREEN), ("Feb 2027", "refresh", "release 2", NAVY),
              ("Apr 2027", "refresh", "release 3", NAVY), ("Jun 2027", "refresh", "release 4", NAVY),
              ("Aug 2027", "refresh", "...", NAVY)]
    step = (WIDTH - 60) / (len(events) - 1)
    for i, (when, what, rel, color) in enumerate(events):
        x = 30 + i * step
        d.add(Rect(x - 4, y - 4, 8, 8, fillColor=color, strokeColor=color))
        label(d, x, y + 12, when, size=8, color=colors.black, bold=True)
        label(d, x, y - 16, what, size=7.2)
        label(d, x, y - 26, rel, size=7.2)
    label(d, WIDTH / 2, 70, "every ~61 days at 03:00 (Europe/Berlin); a missed run is caught up the next night",
          size=7.5, color=GREY)
    return d


def cicd():
    d = Drawing(WIDTH, 92)
    items = [("Team member", ["pushes a branch,", "opens a pull request"]),
             ("Actions: test job", ["builds the image,", "runs all tests"]),
             ("Merge into main", ["after review", "(branch protection)"]),
             ("Actions: deploy job", ["SSH to the server", "(only with secrets)"]),
             ("Server: update.sh", ["git pull, rebuild,", "restart; data kept"])]
    w, gap = (WIDTH - 4 * 14) / 5, 14
    for i, (title, lines) in enumerate(items):
        x = i * (w + gap)
        fill = GREEN_BG if i == 4 else BLUE_BG
        box(d, x, 24, w, 50, [title, *lines], fill=fill, stroke=GREEN if i == 4 else NAVY, size=7.6)
        if i:
            arrow(d, x - gap, 49, x, 49)
    label(d, WIDTH / 2, 6, ".github/workflows/deploy.yml  -  code changes go online automatically; the data refresh runs "
                           "on the server by itself", size=7.2)
    return d


# ---------------------------------------------------------------------------
# Document
# ---------------------------------------------------------------------------


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(GREY)
    canvas.drawString(2 * cm, 1.2 * cm, "EV charging site recommender, Baden-Württemberg - deployment and data refresh")
    canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"page {doc.page}")
    canvas.restoreState()


def build():
    s = []
    # Page 1: summary
    s += [Spacer(1, 1.2 * cm), p("Deployment and automatic data refresh", TITLE), Spacer(1, 4),
          p("EV charging site recommender for Baden-Württemberg (DS500, team Arun, Marko, Roland)", SUB),
          Spacer(1, 0.8 * cm), p("What it does, in short", H2)]
    s += bullets([
        "<b>Hosts the whole app on one server</b> in Docker containers: the recommender page (<i>/app/</i>), the data "
        "explorer (<i>/explorer/</i>) and the mock-up (<i>/mockup/</i>), with a secure connection (HTTPS) when a domain "
        "is set.",
        "<b>Refreshes the data on its own about every two months</b> (61 days, at night): newest charging register, "
        "parking and OpenStreetMap data are downloaded; candidates and 500 m cells are rebuilt and scored again.",
        "<b>Keeps the trained model</b>: the random forest and its training data (occupancy from the ~44 GB history) "
        "are carried over byte for byte and used to score the new data. Retraining happens only on purpose, and a "
        "retrained model goes online only if it is not worse.",
        "<b>Checks every new release</b> (8 checks) before anything changes. A failed refresh changes nothing: the "
        "current data stays online, the problem is logged and reported, and it is tried again the next night.",
        "<b>Replaces the old data completely</b>: website files switch in one step, database tables are swapped in one "
        "transaction, downloads and old releases are deleted (the previous release is kept for a rollback).",
        "<b>Deploys code changes automatically</b>: tests and image build on every pull request; after a merge into "
        "main the server updates itself.",
    ])
    s += [Spacer(1, 6), p("Main pieces", H2), table([
        ["Piece", "File", "Role"],
        ["Containers", "docker-compose.yml, Dockerfile", "web (Caddy), api (Flask), scheduler, db (Postgres)"],
        ["Refresh and releases", "src/refresh.py", "import, run, schedule, status, rollback, load-db"],
        ["Checks", "src/release_checks.py", "8 checks a release must pass before it goes online"],
        ["Database load", "src/load_database.py --website", "refreshed files as tables, swapped in one transaction; other tables kept"],
        ["Web server", "deploy/Caddyfile", "pages, public data files only, status, error reports"],
        ["Server setup / update", "deploy/setup-server.sh, deploy/update.sh", "Docker, firewall, swap, start; pull and restart"],
        ["Automation of code", ".github/workflows/deploy.yml", "tests + build on pull requests, deploy after merge"],
        ["Settings", ".env (template deploy/.env.example)", "interval, hour, retraining, thresholds, domain, webhook"],
        ["Tests", "tests/test_refresh.py", "refresh, failure handling, checks, schedule, rollback, tables"],
        ["Guide", "docs/deployment.md", "full text of this document with commands"],
    ], [3.4 * cm, 5.6 * cm, WIDTH - 9 * cm])]
    s.append(PageBreak())

    # Page 2: architecture
    s += [p("1. What runs on the server", H1), architecture(), Spacer(1, 6), table([
        ["Container", "What it does"],
        ["web (Caddy)", "Serves the pages and the JSON / GeoJSON files of the release that is online. Model files, "
                        "Parquet tables and raw data are never public. Gets an HTTPS certificate by itself."],
        ["scheduler", "Imports the team's data folder on the first start, then runs the refresh about every two "
                      "months. All commands: <i>docker compose exec scheduler python src/refresh.py ...</i>"],
        ["api (Flask)", "Results from the database as JSON under /api/ (read-only). Also receives the error reports the pages "
                        "send and appends them to logs/error.log."],
        ["db (Postgres 17)", "The refreshed data files as tables; table _release says which release it holds. Port only on "
                             "the server itself (access through an SSH tunnel). Can be swapped for the team's Neon "
                             "database with DATABASE_URL."],
    ], [3.2 * cm, WIDTH - 3.2 * cm]), Spacer(1, 4),
          p("Data lives in Docker volumes, so code updates never touch it. Recommended server: Ubuntu 24.04, 4 cores, "
            "8 GB memory, 80 GB disk (about 8 to 15 euros a month).", SMALL)]
    s.append(PageBreak())

    # Page 3: refresh flow
    s += [p("2. The automatic refresh, step by step", H1),
          p("Every step runs inside a new release folder next to the one that is online. Visitors keep seeing the old "
            "release until step 11."), refresh_flow()]
    s.append(PageBreak())

    # Page 4: refreshed vs fixed, trained model
    s += [p("3. What is refreshed and what stays fixed", H1), table([
        ["Data", "Every 2 months?", "Why"],
        ["Charging register (Bundesnetzagentur)", "Yes, if newer", "Newest dated file found on the official download "
                                                                  "page; new stations lower nearby predictions"],
        ["Supply gap layer", "Yes", "Uses the register"],
        ["Parking: MobiData BW, OpenStreetMap, combined", "Yes", "Candidate sites are public parking sites"],
        ["OpenStreetMap: roads, road points, places, substations, power lines", "Yes", "Features of candidates and cells"],
        ["Candidates, cells, features, predictions, sizing, page files", "Rebuilt", "Depend on the refreshed inputs"],
        ["Boundaries, Zensus 2022, electric car share, income, traffic counts", "No", "Published once or yearly; "
                                                                                   "kept in static-raw"],
        ["Training data: occupancy, hourly profile, virtual sites", "No", "Needs the ~44 GB weekly history on a team "
                                                                         "computer"],
        ["Trained model: forests, model_meta.json, training table, validation", "No (by default)", "See below"],
    ], [6.4 * cm, 2.6 * cm, WIDTH - 9 * cm], shade={7: GREEN_BG, 8: GREEN_BG}), Spacer(1, 8),
          p("Why the trained model is kept", H2),
          p("The model learns from observed station occupancy. That history is not on the server, so retraining there "
            "would learn from exactly the same observations. The refresh therefore keeps the validated model and its "
            "training table unchanged (a SHA-256 fingerprint of every file is compared with the release before) and "
            "uses it to score the new candidates and cells. The model changes only on purpose:")]
    s += bullets([
        "<b>New occupancy history:</b> the team builds the training data on the computer with the history and imports "
        "the data folder; a folder without a model is trained during the import.",
        "<b>Retraining on the server:</b> <i>python src/refresh.py run --retrain</i> or RETRAIN_MODEL=true. The new "
        "model goes online only if its spatial cross-validation rank correlation (Spearman) for AC and DC is at most "
        "0.05 below the current model's; otherwise the current model stays.",
    ])
    s += [Spacer(1, 6), p("Over the year", H2), timeline()]
    s.append(PageBreak())

    # Page 5: checks and folders
    s += [p("4. Checks before a release goes online", H1), table([
        ["#", "Check", "Catches"],
        ["1", "Every file the pages and the model need exists; every JSON / GeoJSON file can be read", "Failed step, broken file"],
        ["2", "Page files have the data version app/app.js expects", "Page refusing its data"],
        ["3", "No refreshed file lost more than 20 % of its rows", "Broken or partial download"],
        ["4", "Stations of the new register lie in Baden-Württemberg", "Changed file format"],
        ["5", "Every predicted occupancy is between 0 and 1", "Broken predictions"],
        ["6", "Training data and trained model are byte-identical to before", "Accidental change of the model"],
        ["7", "Installed scikit-learn = version the model was trained with", "Model loading differently"],
        ["8", "After retraining: ranking not worse than the current model (tolerance 0.05)", "A worse model going online"],
    ], [0.7 * cm, 10.3 * cm, WIDTH - 11 * cm]), Spacer(1, 4),
          p("Any failed check stops the release: nothing changes online. The results are stored in the release's "
            "release.json.", SMALL), Spacer(1, 8),
          p("5. Folders on the server", H1), release_folders()]
    s.append(PageBreak())

    # Page 6: first deployment and commands
    s += [p("6. First deployment", H1)]
    s += bullets([
        "<b>Rent a server</b> with Ubuntu 24.04 (4 cores, 8 GB memory, 80 GB disk).",
        "<b>Run the setup script as root:</b> installs Docker, a firewall (SSH, HTTP, HTTPS only) and 4 GB swap, "
        "clones the code into /opt/ev-charging, writes .env with a random database password and starts everything.",
    ])
    s.append(code("ssh root@<server>\n"
                  "curl -fsSL https://raw.githubusercontent.com/rolandluh/data_science_project/main/deploy/setup-server.sh -o setup.sh\n"
                  "BRANCH=main bash setup.sh"))
    s += bullets(["<b>Copy the team's data folder</b> (with the training data and the model, without the weekly "
                  "history). The scheduler imports it within 15 minutes."])
    s.append(code("rsync -av --exclude historie --exclude historie_parquet data/ root@<server>:/opt/ev-charging/seed/data/"))
    s += bullets(["<b>Open</b> http://&lt;server IP&gt;/ . For a domain: DNS A record to the server, "
                  "SITE_ADDRESS=ev.example.de in .env, then <i>docker compose up -d</i>."])
    s += [p("Everyday commands (in /opt/ev-charging)", H2), code(
        "docker compose ps                                            containers and health\n"
        "docker compose exec scheduler python src/refresh.py status   releases, last result, next refresh\n"
        "docker compose exec scheduler python src/refresh.py run      refresh now\n"
        "docker compose exec scheduler python src/refresh.py run --retrain\n"
        "docker compose exec scheduler python src/refresh.py rollback previous release back online\n"
        "docker compose logs -f scheduler                             what the refresh is doing\n"
        "curl http://localhost/status.json                            public status\n"
        "ssh -L 5432:localhost:5432 root@<server>                     database access from your computer"),
          Spacer(1, 6), p("7. Code changes go online automatically", H1), cicd(), Spacer(1, 4),
          p("Repository secrets needed for the deploy job: DEPLOY_HOST, DEPLOY_USER, DEPLOY_SSH_KEY, "
            "DEPLOY_KNOWN_HOSTS. Without them the job does nothing; tests and the build still run.", SMALL)]
    s.append(PageBreak())

    # Page 7: settings and limits
    s += [p("8. Settings (.env)", H1), table([
        ["Setting", "Default", "Meaning"],
        ["SITE_ADDRESS", "empty", "Domain for automatic HTTPS; empty = HTTP on the IP address"],
        ["POSTGRES_PASSWORD", "random", "Password of the database container"],
        ["DATABASE_URL", "database container", "Other Postgres database to load, e.g. the team's Neon database"],
        ["LOAD_DATABASE", "true", "false = no database load"],
        ["REFRESH_INTERVAL_DAYS", "61", "Age of the release after which it is refreshed"],
        ["REFRESH_HOUR", "3", "Local hour at which a due refresh starts"],
        ["KEEP_RELEASES", "2", "Releases kept on disk (online + rollback)"],
        ["RETRAIN_MODEL", "false", "Retrain at every refresh (only published if not worse)"],
        ["MAX_ROW_DROP", "0.2", "Largest allowed loss of rows in a refreshed file"],
        ["RETRAIN_MAX_SPEARMAN_DROP", "0.05", "Largest allowed drop of the rank correlation after retraining"],
        ["MIN_FREE_GB", "5", "No refresh with less free disk space"],
        ["NOTIFY_URL", "empty", "Webhook (Slack, Discord, ntfy) told about every result"],
    ], [4.6 * cm, 3.2 * cm, WIDTH - 7.8 * cm]), Spacer(1, 10), p("9. Limits", H1)]
    s += bullets([
        "Training data cannot be refreshed on the server: new occupancy needs the weekly history (tens of GB) on a "
        "team computer, then an import.",
        "Street parking (park-api_car.csv) and traffic counts were added by hand; they stay as imported until the team "
        "imports newer files.",
        "One server, no second copy: the team's data folder is the backup; releases and database are rebuilt from it.",
        "The pages are public to anyone with the address; a password would need basic_auth in deploy/Caddyfile.",
        "The JavaScript agreement test of the optimizer is skipped in the image (no Node.js); it runs on team computers.",
    ])

    doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm,
                            bottomMargin=1.8 * cm, title="Deployment and automatic data refresh",
                            author="DS500 EV charging team", subject="Hosting and data refresh workflow")
    doc.build(s, onFirstPage=footer, onLaterPages=footer)
    print(f"Saved {OUT}")


if __name__ == "__main__":
    build()
