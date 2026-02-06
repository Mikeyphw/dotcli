#!/data/data/com.termux/files/usr/bin/bash

# ADB Permission Manager Script
# Usage: ./grant_permission.sh [APP_ID] [PERMISSION]

# Validate inputs
if [ $# -lt 2 ]; then
    echo "Usage: $0 [APP_ID] [PERMISSION]"
    echo "Example: $0 com.example.app android.permission.WRITE_SECURE_SETTINGS"
    exit 1
fi

appID="$1"
permission="$2"

# Function to establish ADB connection
establish_adb_connection() {
    echo -n "Attempting ADB connection... "
    
    # First connection attempt
    output=$(adb connect 127.0.0.1:5555 2>&1)
    
    # Check for successful connection
    if [[ "$output" =~ "connected to 127.0.0.1:5555" ]] || 
       [[ "$output" =~ "already connected to 127.0.0.1:5555" ]]; then
        echo "Connected successfully!"
        return 0
    fi
    
    # If first attempt failed, try restarting ADB
    echo -n "Failed. Restarting ADB service... "
    
    su -c 'setprop service.adb.tcp.port 5555' >/dev/null 2>&1
    su -c 'stop adbd' >/dev/null 2>&1
    su -c 'start adbd' >/dev/null 2>&1
    sleep 2
    
    # Second connection attempt
    output=$(adb connect 127.0.0.1:5555 2>&1)
    
    if [[ "$output" =~ "connected to 127.0.0.1:5555" ]] || 
       [[ "$output" =~ "already connected to 127.0.0.1:5555" ]]; then
        echo "Connected after restart!"
        return 0
    else
        echo "Failed to connect after restart"
        return 1
    fi
}

# Function to grant permission
grant_permission() {
    echo -n "Granting $permission to $appID... "
    
    result=$(adb -s 127.0.0.1:5555 shell pm grant "$appID" "$permission" 2>&1)
    
    if [ $? -eq 0 ]; then
        echo "Success!"
    else
        echo "Failed: $result"
        return 1
    fi
}

# Main script execution
echo "ADB Permission Grant Script"
echo "=========================="
echo "App ID:     $appID"
echo "Permission: $permission"
echo ""

# Step 1: Establish ADB connection
if ! establish_adb_connection; then
    echo ""
    echo "ERROR: Unable to establish ADB connection"
    echo "Possible solutions:"
    echo "1. Enable USB debugging in Developer options"
    echo "2. Ensure Termux has ADB installed (pkg install android-tools)"
    echo "3. Verify root access is available"
    exit 1
fi

# Step 2: Grant the permission
if ! grant_permission; then
    echo ""
    echo "ERROR: Failed to grant permission"
    echo "Possible reasons:"
    echo "1. Incorrect package name"
    echo "2. Invalid permission name"
    echo "3. Permission cannot be granted this way"
    exit 1
fi

echo ""
echo "Operation completed successfully"
exit 0
