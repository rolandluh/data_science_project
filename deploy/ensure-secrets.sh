#!/usr/bin/env bash
# Writes a random JWT_SECRET (signs the login sessions) into .env if it is missing or empty. An existing one stays.
set -euo pipefail
cd "$(dirname "$0")/.."
if ! grep -q '^JWT_SECRET=.' .env; then
  sed -i '/^JWT_SECRET=/d' .env
  printf '\nJWT_SECRET=%s\n' "$(openssl rand -hex 32)" >> .env
  echo "wrote a random JWT_SECRET to .env"
fi
