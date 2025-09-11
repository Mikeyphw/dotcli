#!/data/data/com.termux/files/usr/bin/bash

UBUNTU=/data/local/tmp/chrootubuntu

export XKB_CONFIG_ROOT="$UBUNTU/usr/share/X11/xkb"
export XDG_RUNTIME_DIR="$UBUNTU/tmp"
 setenforce 0
export CLASSPATH=$(/system/bin/pm path com.termux.x11 | cut -d: -f2)
 /system/bin/app_process / --nice-name=termux-x11 com.termux.x11.CmdEntryPoint :1 & 

