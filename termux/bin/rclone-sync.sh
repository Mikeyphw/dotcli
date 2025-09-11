#!/data/data/com.termux/files/usr/bin/env bash

### rclone environment
export LANG=en_US.UTF-8
export RCLONE_LOG_LEVEL=INFO
export RCLONE_LOG_FILE=/storage/emulated/0/rclone.log
export RCLONE_NO_UPDATE_MODTIME=true
export RCLONE_TRACK_RENAMES=true

# Define the PIDFILE variable
export PIDFILE="/storage/emulated/0/syncd.pid"

# old file dated dir
#export RCLONE_BACKUP_DIR="love:/archive/$(date +%Y)/$(date +%F_%R)"

# old file dated file name
export RCLONE_BACKUP_DIR="love:/old_files"
export RCLONE_SUFFIX="_$(date +%F_%R)"
export RCLONE_SUFFIX_KEEP_EXTENSION=true

LD_LIBRARY_PATH=${HOME}

MODDIR=${0%/*}
TMPDIR=${MODDIR}/.tmp
SYNC_PENDING=${TMPDIR}/${remote}.sync.pend

# Hardcoded binary paths
RCLONE_BIN="/data/data/com.termux/files/usr/bin/rclone"
FUSERMOUNT_BIN="/data/data/com.termux/files/usr/bin/fusermount3"

dump_battery () {
    BATTERY_DUMP="$(dumpsys battery)"
}

battery_level () {
    echo "${BATTERY_DUMP}" | grep level | cut -d ':' -f2 | cut -d ' ' -f2
}

ac_charge () {
    echo "${BATTERY_DUMP}" | grep -w "AC powered" | cut -d ":" -f2 | cut -d " " -f2
}

usb_charge () {
    echo "${BATTERY_DUMP}" | grep -w "USB powered" | cut -d ":" -f2 | cut -d " " -f2
}

echo $$ >> ${PIDFILE}

function wait_for_conditions() {
    while true; do
        sleep 5
        dump_battery

        if [[ $(battery_level) -gt ${SYNC_BATTLVL} ]] || [[ $(battery_level) -eq ${SYNC_BATTLVL} ]] || [[ $(ac_charge) = true ]] || [[ $(usb_charge) = true ]]; then
            echo "Sync battery check success"
        else
            echo "Sync battery check fail - waiting"
            sleep 300
            continue
        fi
        
        if [[ $SYNC_CHARGE = 1 ]]; then
            if [[ $(ac_charge) = true ]] || [[ $(usb_charge) = true ]]; then
                echo "Sync charge check success"
            else
                echo "Sync charge check fail - waiting"
                sleep 300
                continue
            fi
        fi

        if [[ ${SYNC_WIFI} = 1 ]]; then
            if ! ping -I wlan0 -c 1 ${NETCHK_ADDR} >> /dev/null 2>&1; then
                echo "Sync wifi check fail - waiting"
                sleep 300
                continue
            else 
                echo "Sync wifi check success"
            fi
        fi

        break
    done
}

# Initial check for changes
if [[ ! -e ${SYNC_PENDING} ]]; then
    ${HOME}/inotifywait "/storage/emulated/${PROFILE}/${SYNCDIR}" -e modify,create,moved_to,close_write -q -t 30 >> /dev/null 2>&1 && touch ${SYNC_PENDING}
fi

# Main sync loop
SYNC_NEEDED=true
while $SYNC_NEEDED; do
    wait_for_conditions
    
    echo "Syncing..."
    SYNC_OUTPUT=$(${RCLONE_BIN} sync "/storage/emulated/${PROFILE}/${SYNCDIR}" "$CLOUDROOTMOUNTPOINT/${remote}/${SYNCDIR}" \
        --retries-sleep=10m \
        --retries 6 \
        --transfers 1 \
        --multi-thread-streams 1 \
        --stats-one-line 2>&1)
    
    SYNC_RESULT=$?
    echo "$SYNC_OUTPUT"
    
    # Check if sync actually did anything
    if [[ $SYNC_RESULT -eq 0 ]]; then
        if [[ $SYNC_OUTPUT == *"0 Bytes"* ]] || [[ $SYNC_OUTPUT == *"Nothing to transfer"* ]]; then
            SYNC_NEEDED=false
            echo "No changes detected - sync complete"
        fi
    fi
    
    if [[ -e ${SYNC_PENDING} ]]; then
        rm ${SYNC_PENDING}
    fi
    
    # Check for new changes
    if $SYNC_NEEDED; then
        echo "Checking for additional changes..."
        if [[ ! -e ${SYNC_PENDING} ]]; then
            ${HOME}/inotifywait "/storage/emulated/${PROFILE}/${SYNCDIR}" -e modify,create,moved_to,close_write -q -t 30 >> /dev/null 2>&1 && touch ${SYNC_PENDING}
            if [[ -e ${SYNC_PENDING} ]]; then
                echo "New changes detected - will sync again"
            else
                SYNC_NEEDED=false
                echo "No new changes detected - sync complete"
            fi
        fi
    fi
done

echo "Sync completed successfully"
