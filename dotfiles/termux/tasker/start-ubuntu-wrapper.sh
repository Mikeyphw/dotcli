#!/data/data/com.termux/files/usr/bin/bash
sudo bash -c "busybox mount -o remount,dev,suid /data"
  $TERMUX__HOME/chroot-mounts.sh --mount --toast
# Pass all arguments to the original script
~/.local/bin/start-ubuntu "$@"
