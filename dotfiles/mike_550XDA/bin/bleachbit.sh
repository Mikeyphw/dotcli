#!/usr/bin/env bash
set -u
work_dir=$(mktemp -d "${TMPDIR:-/tmp}/bleachbit.XXXXXX") || exit 1
trap 'rm -rf "$work_dir"' EXIT INT TERM
sudo_log="$work_dir/sudo.log"
user_log="$work_dir/user.log"

sudo_rc=0; user_rc=0
sudo bleachbit -c --preset >"$sudo_log" 2>&1 || sudo_rc=$?
bleachbit -c --preset >"$user_log" 2>&1 || user_rc=$?

extract_summary() {
  local log=$1
  local disk files
  disk=$(grep -Eo '[0-9.,]+[[:space:]]+(KB|MB|GB|bytes)' "$log" | tail -1 || true)
  files=$(grep -Eo '[0-9]+[[:space:]]+files?' "$log" | tail -1 || true)
  printf '%s|%s' "${disk:-unknown}" "${files:-unknown}"
}
printf 'sudo: %s\n' "$(extract_summary "$sudo_log")"
printf 'user: %s\n' "$(extract_summary "$user_log")"
if (( sudo_rc != 0 || user_rc != 0 )); then
  printf 'bleachbit failed (sudo=%d user=%d)\n' "$sudo_rc" "$user_rc" >&2
  exit 1
fi
