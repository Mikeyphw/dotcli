#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
[[ $# -ge 1 ]] || { echo "Usage: $0 <remote> [--umount|-u]" >&2; exit 2; }
REMOTE=${1%:}
RCLONE_CONF="${RCLONE_CONFIG:-$HOME/.config/rclone/rclone.conf}"
RCLONE_BIN="${RCLONE_BIN:-$(command -v rclone || true)}"
[[ -x "$RCLONE_BIN" ]] || { echo "rclone not found" >&2; exit 127; }
CLOUD_DIR="/mnt/Cloud/$REMOTE"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/dotcli/rclone-mount"
SAFE_REMOTE=$(printf '%s' "$REMOTE" | tr -c 'A-Za-z0-9_.-' '_')
STATE_FILE="$STATE_DIR/$SAFE_REMOTE.state"
MOUNT_POINTS=("/mnt/runtime/full/emulated/0/$REMOTE" "/mnt/runtime/default/emulated/0/$REMOTE" "/mnt/runtime/read/emulated/0/$REMOTE" "/mnt/runtime/write/emulated/0/$REMOTE")
mkdir -p "$STATE_DIR"
sq(){ local value=${1//\'/\'\\\'\'}; printf "'%s'" "$value"; }
su_mount(){ su -M -c "$1"; }
is_mp(){ mountpoint -q "$1" 2>/dev/null; }
check_remote_exists() {
  local remotes
  if ! remotes="$(timeout 10 "$RCLONE_BIN" listremotes --config "$RCLONE_CONF")"; then
    echo "could not read rclone remotes" >&2
    return 1
  fi
  if ! grep -Fxq "$REMOTE:" <<<"$remotes"; then
    echo "Unknown rclone remote: $REMOTE" >&2
    return 1
  fi
  if ! timeout 20 "$RCLONE_BIN" lsd "$REMOTE:" --max-depth 1 --config "$RCLONE_CONF" >/dev/null; then
    echo "Remote unavailable: $REMOTE" >&2
    return 1
  fi
}
cleanup_owned(){
  [[ -f "$STATE_FILE" ]] || { echo "No Dotcli-owned mount state for $REMOTE; refusing global unmount" >&2; return 2; }
  # shellcheck disable=SC1090
  source "$STATE_FILE"
  local rc=0 mp
  for mp in ${OWNED_BINDS:-}; do
    if is_mp "$mp" && ! su_mount "umount $(sq "$mp")"; then echo "Failed to unmount owned bind: $mp" >&2; rc=1; fi
  done
  if [[ "${OWNED_MAIN:-0}" == 1 ]] && is_mp "$CLOUD_DIR" && ! su_mount "umount $(sq "$CLOUD_DIR")"; then
    echo "Failed to unmount owned rclone mount: $CLOUD_DIR" >&2; rc=1
  fi
  if [[ -n "${RCLONE_PID:-}" ]] && kill -0 "$RCLONE_PID" 2>/dev/null && ! kill "$RCLONE_PID" 2>/dev/null; then
    echo "Failed to stop owned rclone process: $RCLONE_PID" >&2; rc=1
  fi
  if (( rc == 0 )); then rm -f "$STATE_FILE"; else echo "Ownership state retained for retry: $STATE_FILE" >&2; fi
  return "$rc"
}
if [[ "${2:-}" == --umount || "${2:-}" == -u ]]; then cleanup_owned; exit $?; fi
[[ ! -f "$STATE_FILE" ]] || { echo "Dotcli state already exists for $REMOTE; unmount first" >&2; exit 1; }
check_remote_exists
! is_mp "$CLOUD_DIR" || { echo "$CLOUD_DIR already mounted by another invocation" >&2; exit 1; }
su_mount "mkdir -p $(sq "$CLOUD_DIR")"
"$RCLONE_BIN" mount "$REMOTE:" "$CLOUD_DIR" --config "$RCLONE_CONF" --allow-other --vfs-cache-mode full --daemon-timeout 20s &
RCLONE_PID=$!
ready=0
for _ in {1..20}; do
  kill -0 "$RCLONE_PID" 2>/dev/null || break
  if is_mp "$CLOUD_DIR"; then ready=1; break; fi
  sleep .25
done
[[ $ready == 1 ]] || { kill "$RCLONE_PID" 2>/dev/null || true; echo "rclone mount did not become ready" >&2; exit 1; }
owned_binds=()
rollback(){
  local mp
  for mp in "${owned_binds[@]}"; do is_mp "$mp" && su_mount "umount $(sq "$mp")" || true; done
  is_mp "$CLOUD_DIR" && su_mount "umount $(sq "$CLOUD_DIR")" || true
  kill "$RCLONE_PID" 2>/dev/null || true
  rm -f "$STATE_FILE"
}
trap rollback ERR INT TERM
for mp in "${MOUNT_POINTS[@]}"; do
  ! is_mp "$mp" || { echo "Refusing to replace pre-existing mount: $mp" >&2; false; }
  su_mount "mkdir -p $(sq "$mp")"
  su_mount "mount --bind $(sq "$CLOUD_DIR") $(sq "$mp")"
  owned_binds+=("$mp")
done
{
  printf 'RCLONE_PID=%q\n' "$RCLONE_PID"
  printf 'OWNED_MAIN=1\n'
  printf 'OWNED_BINDS=%q\n' "${owned_binds[*]}"
} >"$STATE_FILE.tmp.$$"
mv "$STATE_FILE.tmp.$$" "$STATE_FILE"
trap - ERR INT TERM
echo "Mounted $REMOTE; ownership state: $STATE_FILE"
