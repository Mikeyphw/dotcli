#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
export DISPLAY="${DISPLAY:-:0}"; owned_x11=0; owned_wake=0; x11_pid=''; xfce_pid=''
cleanup(){ [[ -n "$xfce_pid" ]] && kill "$xfce_pid" 2>/dev/null || true; [[ "$owned_x11" == 1 && -n "$x11_pid" ]] && kill "$x11_pid" 2>/dev/null || true; [[ "$owned_wake" == 1 ]] && termux-wake-unlock >/dev/null 2>&1 || true; }
trap cleanup EXIT INT TERM
termux-wake-lock; owned_wake=1
if pgrep -x termux-x11 >/dev/null 2>&1; then echo "Termux:X11 already running; attaching without taking ownership"; else termux-x11 -ac & x11_pid=$!; owned_x11=1; fi
dbus-launch --exit-with-session startxfce4 & xfce_pid=$!; am start --user 0 -n com.termux.x11/.MainActivity >/dev/null; wait "$xfce_pid"
