# Automation and hosting: what we changed and why

As of 22 December 2026. Project: charging site recommender for Baden-Württemberg (Arun, Marko, Roland).

## Summary

The website, the data update and the database already had a first automatic setup, but nothing was hosted, one download
always failed, and the automatic update would have deleted tables in the team database. Two steps of a five-step plan
are now built and tested.

| Step | What it delivers | State on 22 December 2026 |
|---|---|---|
| 1. Reliable downloads | New data can be fetched without a person | Built, tested, pushed; pull request to be opened |
| 2. Web interface and database | Results can be queried; safe database update | Built, tested, pushed; pull request to be opened |
| 3. Monthly update | New data every month without a laptop | Planned |
| 4. Automatic deployment | A merge into `main` goes online by itself | Test part exists; server part planned |
| 5. Setup and upload scripts | Server setup and model upload with one command each | Planned |

**Nothing is online yet, and the monthly update does not run yet.** Both need steps 3 to 5 and a server.

## What we changed and why

### Step 1: reliable downloads (branch `feature/reliable-downloads`)

| Change | Why |
|---|---|
| All refreshed downloads go through one new file, `src/download.py` | The same error handling everywhere, in one place |
| A failed download is tried again after 10, 30 and 90 seconds | Public servers are sometimes busy for a moment |
| A file only counts when it is complete; until then it has a temporary name | A broken connection must not leave half a file that looks finished |
| The newest charging register is looked up on the official download page | The fixed address in the code no longer existed |
| Requests to OpenStreetMap now name our program, and a second server is used if the first fails | The parking download was refused every time because of the standard program name |
| If a source stays unreachable, the data of the last release is kept and this is recorded | One missing source should not stop the whole update |
| A release needs the future demand file with all 44 districts | Without it the optimizer only warned and used a flat growth rate |

### Step 2: web interface and database (branch `feature/flask-api`)

| Change | Why |
|---|---|
| New web interface with Flask, `src/api.py`: districts, candidate sites, charging stations | Results can be searched and used by other programs, not only seen on the map |
| It can only read, limits every answer to 1,000 rows and keeps answers for five minutes | Visitors cannot change data, and repeated questions do not reach the database |
| New option `--website` in `src/load_database.py` replaces only the tables that an update changes | The old option would have deleted the operator and mock-up tables in the team database |
| All tables are exchanged in one step | Readers see the complete old or the complete new data, never a mixture |
| A database update stops at 900 MB, and an unfinished copy is removed | The free plan ends at 1 GB. The old data stays when an update is stopped |
| The regular health check does not ask the database | The free database plan has limited hours per month; it can sleep when nobody uses it |
| The automatic tests start a temporary database and the web interface | Database mistakes are found before a merge |

The team database was then updated with the current team data: 18 tables with 643,863 rows. All other tables were kept.
It uses 345 MB of the free 1 GB. The size does not grow with every update, because new tables replace the old ones. Only
during an update do both exist for a moment (about 455 MB).

The data itself is not on GitHub, only the program that loads it. Passwords are not on GitHub either.

### What we checked

| Check | Result |
|---|---|
| Automatic tests with both branches combined | 85 passed, 12 skipped (they need files or programs that are missing in the test folder) |
| Model features compared with the real data | 8 of 8 tests passed; the trained model fits the code, no retraining needed |
| Website files rebuilt from the team data | Same figures as the run of 20 December |
| Website in the browser | Tübingen with a budget of 1,000,000 euros: 6 fast charging sites recommended |
| Memory of web server and web interface | Under 100 MB together |
| Speed of the web interface with the team database | First request about 2 seconds, repeated request about 1 millisecond |

The first request is slow because the database is in the United States. The map therefore keeps reading its files from
our own server and does not depend on the database.

Not checked yet: a complete update with new data from start to finish, and the setup on a real server.

## How the automation will work

There are two separate automations. One brings new **data**, the other brings new **code**.

### New data, every month

<!-- diagram: monthly -->
```mermaid
flowchart LR
  A[Start: monthly or by button] --> B[Download new data] --> C[Rebuild and score sites] --> D{All checks passed?}
  D -- yes --> E[Update database] --> F[Update website] --> G[Report success]
  D -- no --> H[Keep old data online, report failure]
```

1. **Start.** GitHub starts the job once a month at night. A button starts it at any other time.
2. **Fetch the base package.** The job gets the trained model and the data that does not change from private storage.
   Our repository is public, so this package must not be stored in it.
3. **Download new data.** The charging register, the parking sites and the OpenStreetMap data come directly from their
   sources.
4. **Rebuild.** Candidate sites and their features are calculated again from the new data.
5. **Score.** The trained model predicts the occupancy of every candidate site. The model itself is not changed.
6. **Check.** Are all files there and readable? Did a file lose more than 20 % of its rows? Are all predictions between
   0 and 1? Is the model unchanged?
7. **Publish.** Only when every check passes are the database and the website switched to the new data.
8. **Report.** The team gets a message, whether it worked or not.

If any step fails, visitors keep seeing the old data. Nothing is half updated.

**Why on GitHub and not on our server?** Preparing the OpenStreetMap data needs several gigabytes of memory. GitHub lends
a computer with enough memory for free to public repositories. Our server then only has to show the website and can be
small and cheap.

**What changes compared with today's code?** The code on `main` lets the server do this work itself every 61 days. When
step 3 is ready, that must be switched off, so that two updates never run at the same time.

**What stays manual?** Training with new occupancy history. It needs about 44 GB of history, which stays on a team
computer. About once a month, one person trains there and uploads only the finished model.

### New code, after every merge into main

<!-- diagram: code -->
```mermaid
flowchart LR
  A[Branch and pull request] --> B[Automatic tests] --> C[Approval and merge] --> D[Build image] --> E[Server starts new version] --> F{Healthy?}
  F -- yes --> G[Online]
  F -- no --> H[Return to previous version]
```

1. **Pull request.** Someone pushes a branch and opens a pull request.
2. **Test.** GitHub builds the program and runs all tests. This part works today.
3. **Merge.** A teammate approves, and the change goes into `main`.
4. **Build.** GitHub builds a finished image: the program with everything it needs, in one package.
5. **Start.** The server downloads the image and starts it. It does not have to build anything itself.
6. **Verify.** If the new version does not answer, the server returns to the previous one.

The data is stored separately from the program. New code never deletes data.

## Monitoring: do we need something like Datadog?

**We need monitoring, but not Datadog.** Datadog is made for companies with many servers. We have one small server and
two automations. Three questions matter to us, and free tools answer them:

| Question | Tool | Cost | State |
|---|---|---|---|
| Is the website reachable? | UptimeRobot opens the page every 5 minutes and sends an email when it fails | Free: 50 pages | To add when the site is online |
| Did the monthly update run? | Healthchecks.io expects a signal from every update and sends an email when it is missing; it allows up to 365 days between two signals | Free: 20 jobs | To add with step 3 |
| Why did something fail? | Log of the job on GitHub; `logs/error.log` on the server | Free | Exists in the code |

The second question is the easiest to forget. An update that **fails** sends a message, but an update that **never
starts** is silent. This can really happen: GitHub switches off scheduled jobs in public repositories after 60 days
without activity, for example after the end of the semester.

The code already has more monitoring than is visible: health checks for the website, the web interface and the database,
an automatic restart after a crash, limited log sizes, a public status page (`/status.json`) with the age of the data,
and a setting (`NOTIFY_URL`) that sends the result of every update to a chat.

**What we would add as our own Python script** is a check of the things that ready-made tools do not know:

- Is the data older than 40 days?
- Is the team database close to its limit of 1 GB?
- Did the predictions change unusually much compared with the last month?

The third one is the most valuable for a data science project. It shows when new data no longer fits the model and
retraining is needed.

### Free tools we compared

| Tool | Free plan | Good for us? |
|---|---|---|
| Healthchecks.io | 20 jobs | **Yes**, for the monthly update |
| UptimeRobot | 50 pages, every 5 minutes, 1 status page. No check for missed jobs or for the certificate of the website | **Yes**, for the website |
| Better Stack | 10 checks for pages and jobs together, 1 status page, for personal use | Good alternative with one account; not confirmed for a monthly job |
| Upptime | Free, runs only with GitHub Actions and opens an issue when the site is down | Alternative without a new account; needs its own repository |
| Uptime Kuma | Free program for our own server | No: when our server fails, the monitoring fails too |
| Cronitor | 5 checks | Too small compared with the others |
| Sentry | Errors in the program, for one user | Later, if `logs/error.log` is not enough |
| Datadog for students | 10 servers, up to two years, not for commercial projects | Only to show it in the presentation; too much for one small server |

## Other good practices, in order of value

### Before the site goes online

| Practice | Why | Effort |
|---|---|---|
| Require passing tests before a merge | Today `main` needs one approval, but a pull request with failing tests can still be merged. Roland can change this in the repository settings | 2 minutes |
| Automatic return to the previous version | A faulty version must not take the site down over the holidays | Part of step 4 |
| Passwords and keys only in GitHub secrets and on the server | The repository is public. GitHub can also block a push that contains a key | 5 minutes |
| A second copy of the base package | The model and the files added by hand cannot be downloaded again | Part of step 5 |
| Reachability check and signal from the monthly update | See the monitoring section | 15 minutes |

### After the site is online

| Practice | Why | Effort |
|---|---|---|
| A separate database user that can only read, for the web interface | Even with a mistake in our code, visitors could not change data | 30 minutes |
| Automatic pull requests for package updates (Dependabot) | Security fixes arrive by themselves. scikit-learn must be excluded, because the model needs its exact version | 15 minutes |
| Security scan of the image in the automatic tests (Trivy) | Finds known weaknesses in the packages we use | 30 minutes |
| Automatic code style check (Ruff) | Finds simple mistakes before a person reads the code | 30 minutes |
| A version number for every trained model | We can always say which model made which prediction | 1 hour |

The efforts are rough estimates for a person. Dependabot, Trivy and Ruff would be new tools in the project, so the team
should agree first.

### What we deliberately leave out

| Tool | Why not |
|---|---|
| Kubernetes | It manages many servers. We have one; Docker Compose is enough, also for the monthly update |
| Jenkins | It needs its own server and maintenance. GitHub Actions already runs our tests |
| A second server for testing | The same containers can be started on any team computer |

## Who has to do what

| Task | Who |
|---|---|
| Open the pull requests for steps 1 and 2 | Arun |
| Approve them | Roland or Marko |
| Require passing tests for `main` in the repository settings | Roland |
| Decide when pull request 37 is merged; it changes the model inputs, so the model must be trained again | Team |
| Decide where the base package is stored (private) | Team |
| Get the server and add its access data as GitHub secrets | Arun with Roland |
| Build steps 3 to 5 | Planned next |

## Sources for the outside facts

Checked on 22 December 2026. Prices and free plans can change.

- GitHub switches off scheduled jobs after 60 days without activity:
  <https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows>
- Computers that GitHub lends to public repositories:
  <https://docs.github.com/en/actions/reference/runners/github-hosted-runners>
- UptimeRobot: <https://uptimerobot.com/pricing/>
- Healthchecks.io: <https://healthchecks.io/pricing/> and <https://healthchecks.io/docs/api/> (365 days)
- Better Stack: <https://betterstack.com/pricing>
- Upptime: <https://github.com/upptime/upptime>
- Uptime Kuma: <https://github.com/louislam/uptime-kuma>
- Cronitor: <https://cronitor.io/pricing>
- Sentry: <https://sentry.io/pricing/>
- Datadog for students: <https://studentpack.datadoghq.com/>
- Limits of the free database plan: <https://neon.com/docs/introduction/plans>
