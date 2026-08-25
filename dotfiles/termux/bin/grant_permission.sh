#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
[[ $# -eq 2 ]] || { echo "Usage: $0 APP_ID PERMISSION" >&2; exit 2; }
app_id="$1"; permission="$2"; endpoint="127.0.0.1:5555"; command -v adb >/dev/null || { echo "adb required" >&2; exit 127; }
changed_adbd=0; prior_port=''
restore_adbd(){ if [[ "$changed_adbd" == 1 ]]; then if [[ -n "$prior_port" ]]; then su -c "setprop service.adb.tcp.port '$prior_port'" >/dev/null 2>&1 || true; else su -c 'setprop service.adb.tcp.port -1' >/dev/null 2>&1 || true; fi; su -c 'stop adbd; start adbd' >/dev/null 2>&1 || true; fi; }
trap restore_adbd EXIT INT TERM
if ! timeout 8 adb connect "$endpoint" 2>&1 | grep -Eq 'connected to|already connected to'; then command -v su >/dev/null || { echo "ADB unavailable and root fallback unavailable" >&2; exit 1; }; prior_port="$(getprop service.adb.tcp.port 2>/dev/null || true)"; su -c 'setprop service.adb.tcp.port 5555; stop adbd; start adbd'; changed_adbd=1; sleep 1; timeout 8 adb connect "$endpoint" 2>&1 | grep -Eq 'connected to|already connected to' || { echo "ADB connect failed" >&2; exit 1; }; fi
adb -s "$endpoint" shell pm grant "$app_id" "$permission"; echo "Granted $permission to $app_id"
