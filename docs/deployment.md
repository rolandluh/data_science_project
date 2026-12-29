# Deployment: hosting the app on a server with automatic data refresh

The recommender page (`app/`), the data explorer (`explorer/`) and the concept mock-up (`mockup/`) run on one rented
Linux server (a virtual private server) in Docker containers. Every month the server downloads the newest data on
its own, scores the candidate sites again with the trained model, checks the result, replaces the data in the
database and on the website, and deletes the old files. Nobody has to be logged in for this.

Overview as a PDF with diagrams: `docs/deployment_workflow.pdf` (built by `python docs/make_deployment_pdf.py`).

## What runs on the server

| Container | Image | What it does |
|---|---|---|
| `web` | Caddy (web server) | Serves the pages and the data files of the release that is online; gets a certificate for a secure connection (HTTPS) automatically when a domain is set; passes `/api/` and the pages' error reports to `api` |
| `scheduler` | this project (`Dockerfile`) | Imports the team's data on the first start, then runs `src/refresh.py` about every month |
| `api` | this project | `src/api.py` (Flask, run by Gunicorn): results from the database as JSON under `/api/`, and the pages' error reports to `logs/error.log` |
| `db` | Postgres 17 | Holds the refreshed data files as tables (`src/load_database.py --website`); reachable only from the server itself |

Data lives in Docker volumes, so code updates never touch it: `ev-data` (releases, static inputs, status),
`ev-logs`, `pgdata` (database), `caddy-data` (certificates).

```
                         internet
                            |
                  web (Caddy, ports 80/443)
        /app/  /explorer/  /mockup/    /data/processed/*.json   /status.json   /log-error
           |                                  |                      |              |
     code checkout                ev-data volume: current -> releases/<newest>     api (Flask)
                                              ^
                    scheduler (src/refresh.py) writes releases, switches "current", loads db (Postgres)
```

## Releases: how old data is replaced without breaking the site

A **release** is one complete `data/processed` folder (plus the reports in `docs/results` and a `release.json`
describing it) under `/data/releases/<date_time>/`. The website always serves `/data/current`, a link to one release.

- A new release is built next to the one that is online; visitors never see half-finished files.
- Only when every check passes is the link switched, in a single step.
- The database is replaced the same way: the new tables are loaded into a separate schema (`ev_staging`) and swapped
  in with one transaction (`load_database.py --website`). Tables that are not part of a refresh (operators, mock-up,
  daily occupancy) are left alone. Readers see the complete old or the complete new data.
- After a successful refresh the downloaded raw files and all but the newest two releases are deleted
  (`KEEP_RELEASES`). The previous release stays for a rollback.
- Every download is tried four times and saved only when complete (`src/download.py`). If MobiData BW or OpenStreetMap
  stays unreachable, the refresh keeps that source's file of the current release and lists it under `kept_files` in
  `release.json`; the other sources are still refreshed. The release goes online, but the update is reported as a
  problem (`NOTIFY_URL`, Healthchecks.io, `sources_not_updated` in `/status.json`), so old data is noticed.
- If anything else fails (pipeline step, check, database), the new release is deleted and the current one stays
  online and untouched. The failure is written to `logs/error.log`, the refresh log and `refresh-status.json`, and
  sent to `NOTIFY_URL` if set. The scheduler tries again the next night.
- If a refresh is killed from outside (the server runs out of memory, the container restarts, the server
  reboots), the scheduler notices at its next check: it deletes the unfinished release, records the run as
  `interrupted` and reports it. The release online was never touched.

## What is refreshed and what stays fixed

| Data | Refreshed every month? | Why |
|---|---|---|
| Charging register (Bundesnetzagentur) | Yes, when a newer file is published | The newest `Ladesaeulenregister_<date>.csv` is found on the official download page; existing stations lower the predictions of nearby candidates |
| Supply gap layer | Yes, with the register | Uses the register |
| MobiData BW parking, OpenStreetMap parking, combined parking | Yes | Candidate sites are public parking sites |
| OpenStreetMap extract: roads, road points, places, substations, power lines | Yes | Features of candidates and cells |
| Candidates, 500 m cells, their features, predictions, sizing, page files | Yes, rebuilt | They depend on the refreshed inputs |
| Boundaries, Zensus 2022, electric car share, income, traffic counts | No | Published once or yearly; kept in `static-raw` |
| **Training data**: daily occupancy, hourly profile, virtual sites, history snapshot | **No** | Built from the ~44 GB weekly history on a team computer (`src/extract_occupancy.py`, `src/extract_profile.py`) |
| **Trained model**: `model/model_*.joblib`, `model_meta.json`, training table, cross-validation results, `validation.json` | **No** (by default) | See below |

### Why the trained model is kept

The model learns from observed station occupancy. That history is not on the server, so retraining there would learn
from exactly the same observations and could only change the result through the refreshed features of the training
sites. Instead the refresh keeps the validated model and its training table byte for byte (checked with a fingerprint
of every file) and scores the new candidates and cells with it. The model is changed on purpose only:

- **New occupancy history from the team:** build the training data on the computer with the history, then import the
  data folder (below). A folder without the complete model is refused, because an unfinished upload looks the same;
  `import <folder> --retrain` trains a new model on purpose.
- **Retrain on the server:** `python src/refresh.py run --retrain`, or `RETRAIN_MODEL=true` in `.env` for every refresh.
  The new model is published only if its spatial cross-validation rank correlation (Spearman) for AC and DC is at most
  `RETRAIN_MAX_SPEARMAN_DROP` (0.05) below the current model's; otherwise the current model stays online.

## Checks before a release goes online (`src/release_checks.py`)

1. Every file the pages and the model need exists (also `future_demand_now_bw.xlsx`), every JSON / GeoJSON file can be
   read, and the page has future demand factors for all 44 districts. Without them the optimizer would only warn and
   use a flat growth rate.
2. The page files have the data version `app/app.js` expects.
3. No refreshed file lost more than 20 % of its rows against the current release (`MAX_ROW_DROP`), which catches a
   broken or partial download.
4. The stations of the new register lie in Baden-Württemberg (catches a changed file format).
5. Every predicted occupancy is a number between 0 and 1.
6. Training data and trained model are unchanged (unless retrained on purpose).
7. The installed scikit-learn is the version the model was trained with (a saved forest can load differently).
8. After a retraining: the new model ranks sites at least as well as the current one, within the tolerance.

The results are stored in the release's `release.json` together with the register date, the time of every step, the
package versions and a fingerprint of every frozen file.

## First deployment

**1. Rent a server.** Ubuntu 24.04, 4 processor cores, 8 GB memory, 80 GB disk is comfortable (for example Hetzner
CX32 / CPX31, about 8 to 15 euros a month). The OpenStreetMap step needs a few GB of memory; the setup adds 4 GB swap.

**2. Run the setup script** as root on the server. It installs Docker, a firewall (only SSH, HTTP and HTTPS open)
and automatic security updates, clones the code, writes `.env` with a random database password and starts the containers:

```bash
ssh root@<server>
curl -fsSL https://raw.githubusercontent.com/rolandluh/data_science_project/main/deploy/setup-server.sh -o setup.sh
BRANCH=main bash setup.sh          # BRANCH=feature/deployment until the pull request is merged
```

If the repository is private, clone it with a read-only deploy key first (GitHub: repository -> Settings -> Deploy keys)
and set `REPO_URL=git@github.com:rolandluh/data_science_project.git`.

The script also runs `deploy/harden-server.sh`: SSH (the remote login) then accepts only keys, no passwords. If no key is
saved for the user, password login stays on and a warning says what to do. On a server that already exists, run it once:
`bash deploy/harden-server.sh`. Keep the window open and test the login in a second one. Some security updates need a
restart; the server does not restart by itself (`ls /var/run/reboot-required`, then `reboot`).

**3. Copy the team's data folder** to the server. It must contain the training data and the trained model:
`data/processed/` with `auslastung_taeglich_bw.parquet`, `auslastung_stationen_bw.parquet`, `historie_bw.geojson`,
`auslastung_stundenprofil_bw.json`, `virtuelle_standorte_bw.parquet`, `future_demand_now_bw.xlsx` and `model/`, plus `data/raw/` with the files
added by hand (KBA grid, income, traffic counts, street parking). Leave out the weekly history:

```bash
# on the computer that has the data (Git Bash / Linux / macOS)
rsync -av --exclude historie --exclude historie_parquet data/ root@<server>:/opt/ev-charging/seed/data/
```

The scheduler imports the folder when no file has changed between two checks (15 to 30 minutes after the upload), or
start it when the upload is finished: `docker compose exec scheduler python src/refresh.py import /seed`. Missing layers
are built, everything is checked, loaded into the database and put online. Afterwards the scheduler computes the
results once with the code on the server (see "Code updates"); the site stays online during that time.

**4. Open the site:** `http://<server IP>/`. For a domain, point its DNS A record at the server, set
`SITE_ADDRESS=ev.example.de` in `/opt/ev-charging/.env` and run `docker compose up -d`; Caddy gets the certificate.

## Everyday commands (in `/opt/ev-charging` on the server)

```bash
docker compose ps                                              # containers and their health
docker compose exec scheduler python src/refresh.py status     # releases, last result, next refresh
docker compose exec scheduler python src/refresh.py run        # refresh now instead of waiting
docker compose exec scheduler python src/refresh.py run --retrain
docker compose exec scheduler python src/refresh.py rebuild    # same data, results computed again with the current code
docker compose exec scheduler python src/refresh.py rollback   # previous release back online (files and database)
docker compose exec scheduler python src/refresh.py resume     # automatic updates on again after a rollback
docker compose exec scheduler python src/refresh.py load-db    # copy the online release into the database again
docker compose logs -f scheduler                               # what the refresh is doing
docker compose exec scheduler ls logs                          # error.log and refresh-<release>.log
curl http://localhost/status.json                              # public status: release, data dates, next refresh
```

After a **rollback** automatic updates pause, otherwise the next night would bring the same problem back. `status` and
`/status.json` show the pause. `resume`, or a successful `run`, `rebuild` or `import`, ends it.

**Database access** (from your computer, through SSH; the database port is never public):

```bash
ssh -L 5432:localhost:5432 root@<server>
# then connect to postgresql://ev:<POSTGRES_PASSWORD from .env>@localhost:5432/ev  (table _release = release online)
```

To load the refreshed data into the team's Neon database instead, set `DATABASE_URL` in `.env` to its connection
string and run `docker compose up -d`.

## Web interface (`src/api.py`)

Read-only results from the database as JSON. The map does not need it: it reads the release files, so it keeps working
when the database is down.

| Address | Answer |
|---|---|
| `/api/health` | Is the service up? With `?database=1` it also asks the database (not used for the regular check: it would keep a free Neon database awake and use up its monthly hours) |
| `/api/release` | Data release in the database, rows per table |
| `/api/districts` | The 44 districts with their number of candidate sites |
| `/api/candidates?district=08416&type=DC&min_occupancy=0.1&limit=100&offset=0` | Candidate sites, highest predicted occupancy first; every filter is optional |
| `/api/candidates/<id>` | One candidate site |
| `/api/stations?bbox=west,south,east,north&min_kw=50` | Existing charging stations |

At most 1,000 rows per answer. Answers are kept in memory for five minutes, because the free Neon database sleeps when
unused and is far away (United States). Run it on a computer with `python src/api.py` (packages:
`deploy/requirements-server.txt`; the connection string comes from `DATABASE_URL` or `.env.local`).

The database does not grow with every update: the new tables replace the old ones. Only while an update runs do both
exist. An update that fails or would exceed `MAX_DATABASE_MB` removes its unfinished copy.

Update the database by hand (what the refresh does): `python src/load_database.py --website --release <name>`.

## Code updates

`deploy/update.sh` pulls the newest code and rebuilds the containers; the data volumes stay. The GitHub workflow
`.github/workflows/deploy.yml` builds the image and runs the tests on every pull request, and after a merge into
`main` calls `update.sh` on the server over SSH, once these repository secrets exist: `DEPLOY_HOST`, `DEPLOY_USER`,
`DEPLOY_SSH_KEY` (private key of a key pair whose public key is on the server) and `DEPLOY_KNOWN_HOSTS`
(output of `ssh-keyscan <server>`). Without them the deploy job does nothing.

After the restart `deploy/check-site.sh` checks that every container runs and that the page and its data open. If not,
`update.sh` starts the previous code and image again and fails, so the workflow on GitHub turns red.

**New code, same data:** every release stores a fingerprint of the code that computes the results (`params.py`,
`features.py`, `prepare.py`, `predict.py`, `optimize.py`, `app_data.py`). After an update that changes one of them, for
example new costs in `params.py`, the scheduler rebuilds the release that is online, without downloads and with the same
trained model. If the rebuild fails, the current results stay online, the failure is reported, and it is tried again with
the next code change. When `DATA_VERSION` in `app/app.js` changes, the page shows a message instead of the map until the
rebuild is finished.

**Loading time:** the browser keeps the data files and only asks whether they changed. `src/page_files.py` writes a small
border file and a compressed `.gz` copy of every file the pages read, before a release goes online; the web server sends
these copies instead of compressing the files again for every visitor. For a release that is already online, the scheduler
adds missing copies at its next check (when it starts, then every 15 minutes). The results are not computed again.

## Language model of the chat (optional, off by default)

The chat reads messages with rules. A trained language model (`ai/train_assistant.ipynb`, 986 MB) can help with messages the
rules do not fully understand. Without it, or if it is slow or busy, the chat uses its rules only.

1. Copy the model to the server: `assistant-model/assistant.gguf` in the project folder (not in Git).
2. In `.env`: `COMPOSE_PROFILES=assistant` and `ASSISTANT_URL=http://assistant:8099`.
3. `docker compose up -d`. Check: `docker compose ps` and `docker stats --no-stream`.

Off again: put a `#` before both lines, then `docker compose stop assistant && docker compose up -d`.

**Memory.** Measured on a team laptop with 2 processor threads: 1.7 GB while it works, 22 MB while it sleeps (after 10 minutes
without a message), about 3 seconds to wake up, 0.9 seconds per message (median). On a server with 4 GB this is tight: the model
may use at most 2 GB and is stopped first when memory runs out, but a message during the monthly refresh wakes it. Look at
`free -h` before switching it on; 8 GB is comfortable. The speed on the server itself has not been measured yet.

**Quality** (`node ai/compare_chat.mjs`, 29 Dec 2026), 40 messages that were not seen while building: rules 68 %, rules and
model 85 %. The messages were made up for this test, not written by real visitors, so real use can give other numbers.

## Settings (`.env`, template `deploy/.env.example`)

| Setting | Default | Meaning |
|---|---|---|
| `SITE_ADDRESS` | empty (HTTP on the IP) | Domain for automatic HTTPS |
| `JWT_SECRET` | random | Signs the login sessions; a new value logs everybody out |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | empty (button hidden) | "Continue with Google", see `docs/security/setup.md` |
| `ARCJET_KEY`, `ARCJET_MODE` | empty, `LIVE` | Bot protection, see `docs/security/bot-protection.md` |
| `HEALTHCHECK_PING_URL` | empty (off) | Monitoring by healthchecks.io |
| `CONTACT` | empty | Name and email of the person responsible, shown on the public privacy page |
| `POSTGRES_PASSWORD` | random | Password of the database container |
| `DATABASE_URL` | the database container | Other Postgres database to load (for example Neon) |
| `LOAD_DATABASE` | `true` | `false` = no database load |
| `MAX_DATABASE_MB` | `900` | A database load stops above this size and the old data stays (the free Neon plan ends at 1 GB); `0` = no limit |
| `REFRESH_INTERVAL_DAYS` | `30` | Age of the release after which it is refreshed |
| `REFRESH_HOUR` | `3` | Local hour at which a due refresh starts |
| `KEEP_RELEASES` | `2` | Releases kept on disk |
| `RETRAIN_MODEL` | `false` | Retrain at every refresh (gated) |
| `MAX_ROW_DROP` | `0.2` | Largest allowed loss of rows in a refreshed file |
| `RETRAIN_MAX_SPEARMAN_DROP` | `0.05` | Largest allowed drop of the rank correlation after a retraining |
| `MIN_FREE_GB` | `5` | A refresh does not start with less free disk space |
| `NOTIFY_URL` | empty | Webhook told about every refresh result |
| `HEALTHCHECK_URL` | empty | Secret address of a check at Healthchecks.io: email when an update fails or does not arrive in time (test: `python src/refresh.py test-signal`) |

## Limits

- The training data cannot be refreshed on the server: new occupancy needs the weekly history (tens of GB) and
  `src/extract_occupancy.py` / `src/extract_profile.py` on a team computer, then an import.
- The street-parking file (`park-api_car.csv`) and the traffic counts were added by hand; they stay as imported until
  the team imports newer ones.
- One server, no second copy: if the server is lost, set up a new one and import the data folder again (the team's
  data folder is the backup; releases and database are rebuilt from it).
- The pages need a login (`server/`), but anyone may create an account or continue as a guest. The login slows down
  bots and greets people; it does not keep the content secret.
- Without a domain in `SITE_ADDRESS` the site runs on plain HTTP and passwords travel unencrypted. Set a domain before
  people create accounts.
- The accounts are copied once per day, but the copies stay on the same server (`docs/security/setup.md`): download them.
- The JavaScript agreement test of the optimizer is skipped in the image (no Node.js); it still runs on team computers.
