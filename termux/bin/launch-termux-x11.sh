#!/data/data/com.termux/files/usr/bin/bash

# Set the display environment variable
export DISPLAY=:0

termux-wake-lock
termux-x11 -ac &
dbus-launch --exit-with-session startxfce4 &

echo "✅ VNC session started."

# Launch the Termux-X11 app via Android intent
echo "🚀 Launching Termux-X11 app..."
am start --user 0 -n com.termux.x11/.MainActivity

# Wait until Termux-X11 is closed
echo "⏳ Waiting for Termux-X11 to close..."
while pgrep termux-x11 > /dev/null; do
    sleep 2
done

termux-wake-unlock

# Kill any remaining Termux-X11 processes
pkill termux-x11

echo "🛑 Termux-X11 closed. VNC session ended."
