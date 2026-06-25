#!/usr/bin/env bash
set -euo pipefail

DOTCLI_BIN="${DOTCLI_BIN:-dotcli}"
HOST_NAME="mike_androidos"
HOST_USER="mike"
HOST_IP="192.168.15.27"
HOST_PORT="8022"
HOST_HOME="/home/mike"
HOST_KIND="chroot"
HOST_SSH_HOST="u0_a382@192.168.15.27"
HOST_CHROOT_PATH="/data/local/tmp/chrootubuntu/home/mike"

"$DOTCLI_BIN" host add "$HOST_NAME" \
  --user "$HOST_USER" \
  --ip "$HOST_IP" \
  --port "$HOST_PORT" \
  --home "$HOST_HOME" \
  --kind "$HOST_KIND" \
  --ssh-host "$HOST_SSH_HOST" \
  --chroot-path "$HOST_CHROOT_PATH" \
  --update \
  --force

"$DOTCLI_BIN" zsh render -H "$HOST_NAME"
"$DOTCLI_BIN" zsh doctor -H "$HOST_NAME"
"$DOTCLI_BIN" apply -H "$HOST_NAME" --force
