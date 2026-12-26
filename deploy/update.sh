#!/usr/bin/env bash
# Update the server to the newest code of its branch and restart what changed. Run in the project folder on the
# server (the GitHub workflow .github/workflows/deploy.yml calls it after every merge into main).
# The data is not touched: releases, database and static inputs live in Docker volumes.
set -euo pipefail
cd "$(dirname "$0")/.."
git fetch --quiet origin
git pull --ff-only
bash deploy/ensure-secrets.sh
docker compose up -d --build --remove-orphans
docker image prune -f >/dev/null
docker compose ps
