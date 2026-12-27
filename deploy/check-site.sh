#!/usr/bin/env bash
# Does the hosted app work? Every container runs, the page opens, and so does its data when a release is online.
# Used by deploy/update.sh after every code update and by the automatic tests on GitHub. Exit code 0 = it works.
set -uo pipefail
cd "${APP_DIR:-$(dirname "$0")/..}"
WAIT_SECONDS=${WAIT_SECONDS:-120}   # time for the containers to start
PAUSE_SECONDS=${PAUSE_SECONDS:-5}   # three good checks in a row, so a container that keeps crashing is noticed

site=$(sed -n 's/^SITE_ADDRESS=//p' .env | tail -n 1 | tr -d "\"' \r")
host=${site#*://}
host=${host%%[:/,]*}

# Asks like a browser: without a login the answer is then the way to the login page, not an error
opens() {  # opens /path: asks this server, also when the domain is not set up yet
  case "$site" in
    "" | :*) curl -fsS -H "Accept: text/html" -o /dev/null --max-time 10 "http://127.0.0.1$1" ;;
    http://*) curl -fsS -H "Accept: text/html" -o /dev/null --max-time 10 --resolve "$host:80:127.0.0.1" "http://$host$1" ;;
    *) curl -fsS -H "Accept: text/html" -o /dev/null --max-time 10 --resolve "$host:443:127.0.0.1" "https://$host$1" ;;
  esac
}

problem() {  # prints the first problem, or nothing
  local services running service
  services=$(docker compose config --services) || { echo "docker-compose.yml cannot be read"; return; }
  running=$(docker compose ps --status running --services)
  for service in $services; do
    grep -qx "$service" <<<"$running" || { echo "container $service is not running"; return; }
  done
  opens /app/ || { echo "the page /app/ does not open"; return; }
  if grep -qx api <<<"$services"; then
    opens /api/health || { echo "the web interface /api/health does not answer"; return; }
  fi
  if grep -qx auth <<<"$services"; then
    opens /health || { echo "the login server /health does not answer"; return; }
  fi
  if docker compose exec -T web test -e /srv/ev-data/current/release.json; then
    opens /data/processed/app/defaults.json || { echo "the data of the page does not open"; return; }
    docker compose exec -T web test -s /srv/ev-data/current/data/processed/app/defaults.json || { echo "the data of the page is missing"; return; }
  fi
}

good=0
end=$((SECONDS + WAIT_SECONDS))
while :; do
  found=$(problem 2>/dev/null)
  if [ -z "$found" ]; then
    good=$((good + 1))
    if [ "$good" -ge 3 ]; then echo "Site check passed."; exit 0; fi
  else
    good=0
    if [ "$SECONDS" -ge "$end" ]; then echo "Site check failed: $found" >&2; exit 1; fi
  fi
  sleep "$PAUSE_SECONDS"
done
