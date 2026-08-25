#!/bin/bash

CONFIG_FILE="${RCLONE_SERVERS_CONFIG:-$HOME/.config/rclone/servers.conf}"
RCLONE_BIN="${RCLONE_BIN:-$(command -v rclone || true)}"
[ -n "$RCLONE_BIN" ] || { echo "rclone not found in PATH" >&2; exit 127; }
RCLONE_CONFIG="${RCLONE_CONFIG:-$HOME/.config/rclone/rclone.conf}"

while IFS= read -r LINE; do
    # Extract REMOTEPATH (everything before the last :)
    REMOTEPATH=$(echo "$LINE" | rev | cut -d: -f2- | rev)
    # Extract PORT (last part after :)
    PORT=$(echo "$LINE" | rev | cut -d: -f1 | rev)

    # Sanity check
    if [ -z "$REMOTEPATH" ] || [ -z "$PORT" ]; then
        echo "Invalid line: $LINE (skipping)"
        continue
    fi

    [[ "$PORT" =~ ^[0-9]+$ ]] && (( PORT >= 1 && PORT <= 65535 )) || { echo "Invalid port: $PORT" >&2; continue; }
    SAFE_REMOTE="$(printf '%s' "$REMOTEPATH" | tr -c 'A-Za-z0-9_.-' '-' | sed 's/^-*//; s/-*$//')"
    [ -n "$SAFE_REMOTE" ] || { echo "Invalid remote path: $REMOTEPATH" >&2; continue; }
    SERVICE_NAME="rclone-webdav-${SAFE_REMOTE}-$PORT"
    SYSTEMD_SERVICE_FILE="/etc/systemd/system/$SERVICE_NAME.service"

    echo "[Unit]
Description=Rclone WebDAV Service for $REMOTEPATH:$PORT
After=network.target

[Service]
Type=simple
User=mike
ExecStart=$RCLONE_BIN serve webdav $REMOTEPATH \\
  --addr :$PORT \\
  --user mike \\
  --pass a741852 \\
  --vfs-cache-mode full \\
  --buffer-size 64M \\
  --no-checksum \\
  --no-modtime \\
  --transfers 8 \\
  --config $RCLONE_CONFIG
Restart=on-failure

[Install]
WantedBy=multi-user.target" > "$SYSTEMD_SERVICE_FILE"

    systemctl daemon-reload
    systemctl enable "$SERVICE_NAME"
    systemctl start "$SERVICE_NAME"

    echo "Created service: $SERVICE_NAME (port $PORT for $REMOTEPATH)"
done < "$CONFIG_FILE"
