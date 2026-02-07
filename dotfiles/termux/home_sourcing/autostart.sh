# home_sourcing/autostart.sh
#!/usr/bin/env bash
export COLUMNS LINES
# Cursor shape: 2=block, 4=underline, 6=bar
: "${TERMUX_CURSOR_SHAPE:=6}"
printf '\e[%s q' "$TERMUX_CURSOR_SHAPE"

: "${TERMUX__HOME:=$HOME}"

# Mounts (quiet, background) if helper exists
if [[ -x "$TERMUX__HOME/chroot-mounts.sh" ]]; then
  ( "$TERMUX__HOME/chroot-mounts.sh" -m -q >/dev/null 2>&1 & )
fi

# Stop termux-x11 only if running
if command -v pgrep >/dev/null 2>&1 && command -v pkill >/dev/null 2>&1; then
  if pgrep -x termux-x11 >/dev/null 2>&1; then
    if command -v sudo >/dev/null 2>&1; then
      sudo pkill -x termux-x11 >/dev/null 2>&1 || true
    else
      pkill -x termux-x11 >/dev/null 2>&1 || true
    fi
  fi
fi

cd_tmp_dir() {
  local tmp_dir_file="/sdcard/.tmp-dir.txt"
  local tmp_cmd_file="/sdcard/.tmp-cmd.txt"

  [[ -f "$tmp_dir_file" ]] || return 0

  local target_dir
  target_dir="$(<"$tmp_dir_file")"

  if [[ -d "$target_dir" ]]; then
    cd "$target_dir" || return 0
    rm -f "$tmp_dir_file"

    # Default safe: no execution from shared storage unless enabled.
    if [[ -f "$tmp_cmd_file" && "${TERMUX_AUTOSTART_ALLOW_EVAL:-0}" == "1" ]]; then
      local cmd
      cmd="$(<"$tmp_cmd_file")"
      rm -f "$tmp_cmd_file"
      bash -lc "$cmd"
    fi
  else
    printf "Target directory '%s' does not exist.\n" "$target_dir" >&2
  fi
}

cd_tmp_dir
