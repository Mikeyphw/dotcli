#!/usr/bin/env bash
export COLUMNS LINES; : "${TERMUX_CURSOR_SHAPE:=6}"; printf '\e[%s q' "$TERMUX_CURSOR_SHAPE"; : "${TERMUX__HOME:=$HOME}"
[[ -x "$TERMUX__HOME/chroot-mounts.sh" ]] && ( "$TERMUX__HOME/chroot-mounts.sh" -m -q >/dev/null 2>&1 & )
# Do not kill pre-existing Termux:X11. Handoff is session-scoped, never global /sdcard state.
session_id="${TERMUX_SESSION_ID:-${PPID:-$$}}"; handoff_root="${XDG_RUNTIME_DIR:-${TMPDIR:-$HOME/.cache}}/dotcli/autostart/$session_id"; dir_file="$handoff_root/dir"; cmd_file="$handoff_root/cmd"
if [[ -f "$dir_file" ]]; then target_dir="$(cat "$dir_file")"; rm -f -- "$dir_file"; if [[ -d "$target_dir" ]]; then cd "$target_dir" || true; if [[ -f "$cmd_file" && "${TERMUX_AUTOSTART_ALLOW_EVAL:-0}" == 1 ]]; then cmd="$(cat "$cmd_file")"; rm -f -- "$cmd_file"; bash -lc "$cmd"; else rm -f -- "$cmd_file"; fi; fi; fi
rmdir "$handoff_root" 2>/dev/null || true
