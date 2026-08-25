#!/data/data/com.termux/files/usr/bin/bash

LOGFILE="${MOVE_DESTINATIONS_LOG:-/storage/emulated/0/.logs/moveDestinations.log}"
mkdir -p -- "$(dirname "$LOGFILE")" 2>/dev/null || true

log_debug() {
    echo "$(date "+%Y-%m-%d %H:%M:%S") - $1" >> "$LOGFILE"
}

getFileType() {
    local fileName="$1"
    log_debug "getFileType called with fileName='$fileName'"
    local extension="${fileName##*.}"
    extension="${extension,,}"  # Convert to lowercase
    extension="${extension//[[:space:]]/}"  # Trim spaces
    log_debug "Extracted extension='$extension'"

    # Check for Kustom files
    if [[ -n "$move_kustom_files" && "$move_kustom_files" == true && "$extension" =~ ^(klwp|kwgt|klck|kwch)$ ]]; then
        log_debug "Kustom file detected."
        case "$extension" in
            klwp) echo "Kustom/wallpapers" ;;
            kwgt) echo "Kustom/komponents" ;;
            klck) echo "Kustom/lockscreens" ;;
            kwch) echo "Kustom/watch" ;;
            *) echo "Download/Documents" ;;
        esac
        return
    fi

    # Check for Tasker files
    if [[ -n "$move_tasker_files" && "$move_tasker_files" == true && "$extension" == "xml" ]]; then
        IFS='.' read -ra parts <<< "$fileName"
        log_debug "Tasker file parts: ${parts[*]}"
        if [[ ${#parts[@]} -gt 2 ]]; then
            local typeBeforeXML="${parts[-2],,}"  # Convert to lowercase
            log_debug "Tasker type before XML='$typeBeforeXML'"
            case "$typeBeforeXML" in
                prj) echo "Tasker/projects" ;;
                prf) echo "Tasker/profiles" ;;
                tsk) echo "Tasker/tasks" ;;
                scn) echo "Tasker/scenes" ;;
                *) echo "Download/Documents" ;;
            esac
            return
        fi
    fi

    # Check for other file types
    case "$extension" in
        jpg|jpeg|img|png|bmp|tiff|svg|webp)
            log_debug "File is an image."
            echo "Download/Images" ;;
        pdf|doc|docx|odt|rtf|wps|md|ppt|pptx|xls|xlsx|csv|txt|odp)
            log_debug "File is a document."
            echo "Download/Documents" ;;
        epub)
            log_debug "File is a book."
            echo "Books" ;;
        mp3|m4a|aac|ogg|wma|aiff|wav|flac|webm)
            log_debug "File is an audio."
            echo "Download/Audios" ;;
        mp4|ts|m4v|mov|mkv|avi|flv|3gp)
            log_debug "File is a video, checking season/episode pattern."
            hasSeasonEpisodePattern "$fileName" ;;
        zip|7z|rar|tar|gz|bz2|xz|tar.gz|tar.bz2)
            log_debug "File is compressed."
            echo "Download/Compressed" ;;
        exe|msi|app|sh|bat|apk|apks|xapk)
            log_debug "File is a program."
            echo "Download/Programs" ;;
        html|css|js|xml|cs|py|json)
            log_debug "File is code."
            echo "Download/Documents/Code/$extension" ;;
        log)
            log_debug "File is log."
            echo "Logs" ;;
        ttf|otf|woff)
            log_debug "File is a font."
            echo "Download/Fonts" ;;
        gif)
            log_debug "File is a gif."
            echo "Download/GIFs" ;;
        *)
            log_debug "File is general/unknown type."
            echo "Download/General" ;;
    esac
}

hasSeasonEpisodePattern() {
    local filePath="$1"
    log_debug "hasSeasonEpisodePattern called with filePath='$filePath'"
    if [[ "${filePath,,}" =~ (^|[._[:space:]-])s[0-9]{1,2}e[0-9]{1,2}([^0-9]|$) ]]; then
        log_debug "Season/episode pattern matched."
        extractShowName "$filePath"
    else
        log_debug "Season/episode pattern NOT matched."
        echo "Download/Videos"
    fi
}

extractShowName() {
    local filePath="$1"
    local fileName="${filePath##*/}"
    log_debug "extractShowName called with fileName='$fileName'"
    if [[ "${fileName,,}" =~ ^(.+)[._[:space:]-]+s[0-9]{1,2}e[0-9]{1,2}([^0-9]|$) ]]; then
        local prefix_len="${#BASH_REMATCH[1]}"
        local cleanedName
        cleanedName=$(cleanShowName "${fileName:0:prefix_len}")
        log_debug "Extracted show name='$cleanedName'"
        echo "Download/$(sanitizeFolderName "$cleanedName")"
    else
        log_debug "Show name extraction failed, defaulting to Download/Videos"
        echo "Download/Videos"
    fi
}

cleanShowName() {
    local name="$1"
    name="${name//./ }"
    name="${name//_/ }"
    printf '%s\n' "$name" | sed -E 's/[[:space:]]+[0-9]{4}$//; s/[[:space:]-]+$//' | xargs
}

sanitizeFolderName() {
    local name="$1"
    echo "$name" | sed -E 's/\./ /g; s/[<>:"/\\|?*]/_/g; s/\s+/ /g; s/^\s+|\s+$//g'
}

# Check if filename parameter is provided
if [ -z "$1" ]; then
    echo "Usage: $0 filename" >&2
    exit 1
fi

filename="$1"
log_debug "Script started with filename='$filename'"

# Get the determined path and output it to stdout
getFileType "$filename"