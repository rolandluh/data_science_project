#!/usr/bin/env bash
# Update the server to the newest code of its branch and restart what changed. Run in the project folder on the
# server (the GitHub workflow .github/workflows/deploy.yml calls it after every merge into main).
# Afterwards deploy/check-site.sh opens the site. If the new version does not work, the previous code and image are
# started again and this script fails, so the workflow on GitHub turns red.
# The data is not touched: releases, database and static inputs live in Docker volumes. If the update changes how the
# results are computed, the scheduler rebuilds them on its own (src/refresh.py, rebuild).
set -euo pipefail

IMAGES=(ev-charging-app ev-charging-auth)

retag() {  # retag latest previous: gives every image that exists a second name
  local image
  for image in "${IMAGES[@]}"; do
    if docker image inspect "$image:$1" >/dev/null 2>&1; then docker tag "$image:$1" "$image:$2"; fi
  done
}

start() {
  docker compose up -d --remove-orphans "$@" || return 1
  # Caddy reads its settings only when it starts, and the container keeps the old file after git replaced it
  docker compose up -d --no-deps --no-build --force-recreate web
}

main() {  # a function: bash has read all of it before git replaces this file
  cd "$(dirname "$0")/.."
  exec 9>.git/update.lock
  flock -w 1800 9 || { echo "Another update is still running." >&2; exit 1; }

  local old check
  old=$(git rev-parse HEAD)
  git fetch --quiet origin
  git pull --ff-only
  check=$(mktemp)
  cp deploy/check-site.sh "$check"  # the previous version may not have it
  export APP_DIR=$PWD
  retag latest previous

  if bash deploy/ensure-secrets.sh && docker compose build && start && bash "$check"; then
    rm -f "$check"
    docker image prune -f >/dev/null
    docker compose ps
    exit 0
  fi

  echo "The new version $(git rev-parse --short HEAD) does not work. Last messages of the containers:" >&2
  docker compose logs --tail 40 >&2 || true
  echo "Going back to $(git rev-parse --short "$old")." >&2
  git reset --quiet --keep "$old"
  retag previous latest
  if start --no-build && bash "$check"; then
    echo "The previous version is online again. Fix the problem and merge again." >&2
  else
    echo "THE PREVIOUS VERSION DOES NOT WORK EITHER: look at the server (docker compose ps, docker compose logs)." >&2
  fi
  rm -f "$check"
  exit 1
}

main "$@"
