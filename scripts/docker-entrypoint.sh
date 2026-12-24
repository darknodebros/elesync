#!/bin/sh
# Prepare a persistent vault, require a dashboard login, then start EleSync.
# Binding 0.0.0.0 is required inside the container; Compose publishes the port
# on host loopback only. EleSync refuses a non-loopback dashboard without users.
set -eu

vault="${ELESYNC_DIR:-/vault}"
user_name="${ELESYNC_WEB_USER:-admin}"
password="${ELESYNC_WEB_PASSWORD:-}"

mkdir -p "$vault/notes"

if [ "$(id -u)" -eq 0 ]; then
  chown -R elesync:elesync "$vault"
fi

run_as_app() {
  if [ "$(id -u)" -eq 0 ]; then
    if command -v setpriv >/dev/null 2>&1; then
      setpriv --reuid=elesync --regid=elesync --init-groups -- "$@"
    else
      su -s /bin/sh elesync -c 'exec "$0" "$@"' -- "$@"
    fi
  else
    "$@"
  fi
}

if [ -z "$password" ]; then
  echo "ELESYNC_WEB_PASSWORD must be set. Docker publishes the dashboard through a non-loopback bind, and EleSync refuses that without a login." >&2
  exit 1
fi

# Create the dashboard user on first start. An existing account is left
# unchanged: updating ELESYNC_WEB_PASSWORD later does not rotate the stored
# password. Use `ele web adduser` inside the container to change it.
if ! run_as_app ele --vault "$vault" web listusers | grep -Fq -- "$user_name"; then
  ELESYNC_WEB_PASSWORD="$password" run_as_app ele --vault "$vault" web adduser "$user_name"
fi

exec_app() {
  if [ "$(id -u)" -eq 0 ]; then
    if command -v setpriv >/dev/null 2>&1; then
      exec setpriv --reuid=elesync --regid=elesync --init-groups -- "$@"
    else
      exec su -s /bin/sh elesync -c 'exec "$0" "$@"' -- "$@"
    fi
  else
    exec "$@"
  fi
}

exec_app ele --vault "$vault" web --host 0.0.0.0 --port 7477 --no-browser --allow-insecure-network
