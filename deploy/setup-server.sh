#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 22.04 / 24.04 server (VPS) for the EV charging app. Run as root:
#     curl -fsSL <raw URL of this file> | bash        or        bash deploy/setup-server.sh
# Installs Docker, a firewall, automatic security updates and swap, gets the code, writes .env with a random database
# password and starts the app. SSH accepts only keys afterwards, if a key is saved (deploy/harden-server.sh).
# Settings (environment variables): REPO_URL, BRANCH, APP_DIR. Guide: docs/deployment.md
set -euo pipefail

REPO_URL=${REPO_URL:-https://github.com/rolandluh/data_science_project.git}
BRANCH=${BRANCH:-main}
APP_DIR=${APP_DIR:-/opt/ev-charging}

if [ "$(id -u)" -ne 0 ]; then echo "Run as root (sudo bash $0)"; exit 1; fi

echo "== 1/5 Docker"
if ! command -v docker >/dev/null 2>&1; then
  apt-get update
  apt-get install -y ca-certificates curl git openssl
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

echo "== 2/5 Firewall: SSH, HTTP and HTTPS only"
apt-get install -y ufw
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

echo "== 3/5 Swap (the OpenStreetMap step needs a few GB of memory)"
if ! swapon --show | grep -q .; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi

echo "== 4/5 Code in $APP_DIR (branch $BRANCH)"
if [ ! -d "$APP_DIR/.git" ]; then
  git clone --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"
if [ ! -f .env ]; then
  cp deploy/.env.example .env
  sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" .env
  chmod 600 .env
  echo "   wrote .env (random database password); set SITE_ADDRESS there if you have a domain"
fi
bash deploy/ensure-secrets.sh
mkdir -p seed
bash deploy/harden-server.sh || echo "WARNING: the server is not hardened, run it again: bash deploy/harden-server.sh"

echo "== 5/5 Start"
docker compose up -d --build
docker compose ps

cat <<MSG

Done. Next steps (docs/deployment.md):
  1. Copy the team's data folder to the server, e.g. from your computer:
       rsync -av --exclude historie --exclude historie_parquet data/ root@<server>:$APP_DIR/seed/data/
     The scheduler imports it by itself within 15 minutes (or now:
       docker compose exec scheduler python src/refresh.py import /seed)
  2. Open http://<server IP>/  (or https://<SITE_ADDRESS>/ after setting it in .env and running
       docker compose up -d)
  3. Status:  docker compose exec scheduler python src/refresh.py status
MSG
