#!/usr/bin/env bash
# Makes the server itself safer: security updates of Ubuntu install themselves, and SSH (the remote login) accepts only
# keys, no passwords. Run as root; deploy/setup-server.sh calls it, and it can be repeated on an existing server:
#     bash deploy/harden-server.sh
# Without a saved key, password login stays on: otherwise nobody could enter the server any more.
set -euo pipefail

ETC=${ETC:-/etc} # another folder only in tests

echo "Automatic security updates"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y unattended-upgrades
cat > "$ETC/apt/apt.conf.d/20auto-upgrades" <<'SETTINGS'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
SETTINGS

# The person who runs this must be able to come back with a key
user=${SUDO_USER:-root}
home=$(getent passwd "$user" | cut -d: -f6)
# A key line that starts with options (command=...) may refuse a normal login, so only plain keys count
if ! grep -qE '^(ssh-|ecdsa-|sk-)' "$home/.ssh/authorized_keys" 2>/dev/null; then
  echo "WARNING: no SSH key saved for $user, so password login stays on. From your computer run"
  echo "  ssh-copy-id $user@<server>    and then here    bash deploy/harden-server.sh"
  exit 0
fi

echo "SSH: keys only, no passwords"
settings="$ETC/ssh/sshd_config.d/00-ev-charging.conf" # the first value counts, so the name must sort first
printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\n' > "$settings"
if ! sshd -t; then
  rm -f "$settings"
  echo "The SSH settings would not work, so nothing was changed there." >&2
  exit 1
fi
systemctl try-reload-or-restart ssh # Ubuntu 24.04 starts it on demand: then the next login reads the settings
echo "Keep this window open and test the login in a second one: ssh $user@<server>"
