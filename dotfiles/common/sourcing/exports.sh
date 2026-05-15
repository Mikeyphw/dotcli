export CACHE="${CACHE:-$HOME/.cache}"
export CONFIG="${CONFIG:-$HOME/.config}"
export LOCAL_BIN="${LOCAL_BIN:-$HOME/.local/bin}"
export LOCAL_SHARE="${LOCAL_SHARE:-$HOME/.local/share}"
export MYSCRIPTS="${MYSCRIPTS:-$LOCAL_BIN/myScripts}"
export RCCONFIG="${RCCONFIG:-$CONFIG/rclone/rclone.conf}"

dotcli_context_debug() {
  env | rg '^DOTCLI_(COMMON|CURRENT|HOST_)' || true
}
