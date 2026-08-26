#!/bin/bash
set -uo pipefail
CONFIG_FILE="${RCLONE_SERVERS_CONFIG:-$HOME/.config/rclone/servers.conf}"
RCLONE_BIN="${RCLONE_BIN:-$(command -v rclone || true)}"
[[ -x "$RCLONE_BIN" ]] || { echo "rclone not found in PATH" >&2; exit 127; }
RCLONE_CONFIG="${RCLONE_CONFIG:-$HOME/.config/rclone/rclone.conf}"
[[ -r "$CONFIG_FILE" ]] || { echo "Missing config: $CONFIG_FILE" >&2; exit 1; }
status=0
while IFS= read -r LINE || [[ -n "$LINE" ]]; do
  [[ -n "$LINE" && "$LINE" != \#* ]] || continue
  REMOTEPATH=${LINE%:*}; PORT=${LINE##*:}
  if [[ -z "$REMOTEPATH" || ! "$PORT" =~ ^[0-9]+$ ]] || (( PORT < 1 || PORT > 65535 )); then echo "Invalid line: $LINE" >&2; status=1; continue; fi
  SAFE_REMOTE=$(printf '%s' "$REMOTEPATH" | tr -c 'A-Za-z0-9_.-' '-' | sed 's/^-*//; s/-*$//')
  [[ -n "$SAFE_REMOTE" ]] || { echo "Invalid remote path: $REMOTEPATH" >&2; status=1; continue; }
  SERVICE_NAME="rclone-webdav-${SAFE_REMOTE}-$PORT"; SERVICE_FILE="/etc/systemd/system/$SERVICE_NAME.service"
  tmp=$(mktemp "${TMPDIR:-/tmp}/.${SERVICE_NAME}.XXXXXX") || { status=1; continue; }
  cat >"$tmp" <<EOF
[Unit]
Description=Rclone WebDAV Service for $REMOTEPATH:$PORT
After=network.target
[Service]
Type=simple
User=mike
ExecStart=$RCLONE_BIN serve webdav $REMOTEPATH --addr :$PORT --user mike --pass a741852 --vfs-cache-mode full --buffer-size 64M --no-checksum --no-modtime --transfers 8 --config $RCLONE_CONFIG
Restart=on-failure
[Install]
WantedBy=multi-user.target
EOF
  if ! install -m 0644 "$tmp" "$SERVICE_FILE"; then echo "Failed to install $SERVICE_FILE" >&2; rm -f "$tmp"; status=1; continue; fi
  rm -f "$tmp"
  if ! systemctl daemon-reload || ! systemctl enable "$SERVICE_NAME" || ! systemctl start "$SERVICE_NAME"; then
    echo "Failed to activate service: $SERVICE_NAME" >&2; status=1; continue
  fi
  echo "Created service: $SERVICE_NAME (port $PORT for $REMOTEPATH)"
done < "$CONFIG_FILE"
exit "$status"
