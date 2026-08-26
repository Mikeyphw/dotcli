#!/bin/bash
command -v adb >/dev/null 2>&1 || { echo "Error: adb command not found." >&2; exit 127; }
adb devices | grep -v '^List' | grep -q '[[:space:]]device$' || { echo "No Android devices found." >&2; exit 1; }
shopt -s nullglob
apks=(*.apk); ((${#apks[@]})) || { echo "No APK files found in current directory." >&2; exit 1; }
status=0
for apk in "${apks[@]}"; do
  echo "Found APK: $apk"
  read -r -p "Do you want to install this APK? [y/N] " choice
  case "$choice" in
    y|Y) echo "Installing $apk..."; if ! adb install "$apk"; then echo "Installation failed: $apk" >&2; status=1; fi;;
    *) echo "Skipping $apk";;
  esac
done
(( status == 0 )) && echo "APK installation process complete." || echo "APK installation process completed with failures." >&2
exit "$status"
