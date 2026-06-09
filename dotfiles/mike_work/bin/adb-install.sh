#!/bin/bash

# Check if adb is available
if ! command -v adb &> /dev/null; then
    echo "Error: adb command not found. Please install Android SDK Platform-Tools."
    exit 1
fi

# Check for connected devices
if [ -z "$(adb devices | grep -v List | grep device)" ]; then
    echo "No Android devices found. Please connect a device and enable USB debugging."
    exit 1
fi

# Process each APK file
for apk in *.apk; do
    if [ -f "$apk" ]; then
        echo "Found APK: $apk"
        read -p "Do you want to install this APK? [y/N] " choice
        case "$choice" in
            y|Y)
                echo "Installing $apk..."
                adb install "$apk"
                ;;
            *)
                echo "Skipping $apk"
                ;;
        esac
    else
        echo "No APK files found in current directory."
        exit 1
    fi
done

echo "APK installation process complete."
