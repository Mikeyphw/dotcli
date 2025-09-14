#!/usr/bin/env bash
# dotsync v2.1.0 - Sync dotfiles using Git/Rsync + TOML config
# Adapted to use robust git/rsync workflow

DOTSYNC_VERSION=2.1.0

# --- Defaults ---
DOTFILES_DIR="${DOTFILES_DIR:-.dotfiles}"
CONFIG="$HOME/.dotfiles/dotsync/.dotsyncrc.toml"
BACKUPDIR="$HOME/.backup/${DOTFILES//^\.//}"
GITOPT="-q"
GITSUBOPT="--quiet"
RSYNCOPT="-q"
DOTSYNCOPT=""
UPDATEOPT=""
ALLOPT=""
REMOTEDSPATH="$DOTFILES_DIR/dotsync/bin"
REMOTEBACKUPDIR="\$HOME/.backup/${DOTFILES//^\.//}"
SYMLINK_RECORD="$HOME/.dotsync_symlinks"
trap exit SIGINT

VERBOSE=false
RSYNC=false
SERVER=""

# --- Helpers ---
# Path to Python helper
PYHELPER="$DOTFILES_DIR/dotsync/dotsync_toml_helper.py"

# Query a single value from the TOML config
tomlq() {
    "$PYHELPER" get_value "$1" "$CONFIG"
}

# Query JSON output from the TOML config
tomljson() {
    "$PYHELPER" get_json "$1" "$CONFIG"
}

# Normalize hostname (replace '.' and '-' with '_')
normalize_host() {
    "$PYHELPER" normalize_host "$1"
}

# Ensure script is not running as root
checknotroot() {
    [[ $USER == "root" ]] && { echo "Not running as root"; exit 1; }
}

# Get host address with optional port, fallback to hostname
gethostaddr() {
    "$PYHELPER" get_host_ip_port "$1" "$CONFIG"
}

# --- Config & dotfiles ---
getconfig() {
  CONFIG="${DOTSYNCRC:-$HOME/$DOTFILES_DIR/dotsyncrc.toml}"
  [[ ! -s "$CONFIG" ]] && {
    echo "*** $CONFIG doesn't exist ***"
    exit 1
  }

  local dir
  dir=$(tomlq dotfiles_dir)
  [[ -n "$dir" ]] && {
    DOTFILES="$dir"
    # Use normalized host string for backup dir suffix to avoid special chars
    local norm_dir
    norm_dir=$("$PYHELPER" normalize_host "$DOTFILES")
    BACKUPDIR="$HOME/.backup/$norm_dir"
    REMOTEDSPATH="$DOTFILES_DIR/dotsync/bin"
    REMOTEBACKUPDIR="$HOME/.backup/$norm_dir"
  }
}

checkdirs() {
  [[ ! -d "$HOME/$DOTFILES_DIR" && "$ACTION" != "init" ]] && {
    echo "*** $HOME/$DOTFILES_DIR doesn't exist, run dotsync -I ***"
    exit 1
  }
  [[ ! -e "$BACKUPDIR" ]] && mkdir -p "$BACKUPDIR"
}

getfiles() {
  local chk="${DSHOST:-$(hostname -s)}"
  local host_key
  host_key=$("$PYHELPER" normalize_host "$chk")

  SRCFILES=$("$PYHELPER" get_files_lines "$host_key" "$CONFIG")

  [[ -z "$SRCFILES" ]] && {
    echo "*** No dotfiles found in $CONFIG ***"
    exit 1
  }
}

getrealdotfile() {
  local input="$1"
  SRCFILE="${input%%:*}"
  DSTFILE="${input#*:}"

  # If no explicit destination given, derive from SRC
  [[ "$SRCFILE" == "$DSTFILE" ]] && DSTFILE="$(basename "$SRCFILE")"

  # Apply d.* → .* mapping at ANY path component
  DSTFILE="${DSTFILE//\/d./\/.}"
  DSTFILE="${DSTFILE/#d./.}"

  # Try host-specific variant using Python helper to normalize hostnames
  local REALFILE=""
  local host_variants=("localhost" "$HOSTNAME" "$DSHOST" "$DOMAIN")
  for v in "${host_variants[@]}"; do
    [[ -z "$v" ]] && continue
    local norm_v
    norm_v=$("$PYHELPER" normalize_host "$v")
    local candidate="$HOME/$DOTFILES_DIR/$SRCFILE.d/$norm_v"
    [[ -e "$candidate" ]] && { REALFILE="$candidate"; break; }
  done

  # Fallback to default
  [[ -z "$REALFILE" ]] && REALFILE="$HOME/$DOTFILES_DIR/$SRCFILE"

  # Strip .sh if symlinking into $HOME
  [[ "$REALFILE" == "$HOME/"* && "$DSTFILE" == *.sh ]] && DSTFILE="${DSTFILE%.sh}"

  DOTFILE="$HOME/$DSTFILE"
  DOTFILE_DIR="$(dirname "$DOTFILE")"
}

symlink() {
  # Ensure config and hostname are set
  local hostname="${DSHOST:-$(hostname -s)}"
  local dotfiles_dir="$HOME/$DOTFILES_DIR"
  local backup_dir="$BACKUPDIR"
  local symlink_record="$SYMLINK_RECORD"

  # Call the Python helper to do the symlinking
  "$PYHELPER" symlink_dotfiles "$CONFIG" "$hostname" "$dotfiles_dir" "$backup_dir" "$symlink_record" $([ "$VERBOSE" = true ] && echo "--verbose")
}
# --- Git / Rsync / Remote ---
getgitorigin() {
  ORIGIN=$( [[ -d "$HOME/$DOTFILES_DIR/.git" ]] && git -C "$HOME/$DOTFILES_DIR" config --get remote.origin.url || echo "" )
}

gitremote() {
  getgitorigin
  local target="$1" action="$2" sub="$3" hosts

  if [[ "$target" == "all" ]]; then
    gethosts git
    hosts="$HOSTS"
  else
    validhosttype git "$target"
    hosts="$target"
  fi

  for h in $hosts; do
    local addr; addr=$(gethostaddr "$h")
    if ssh $SSHOPT -o ConnectTimeout=2 "$addr" date >/dev/null 2>&1; then
      if [[ "$action" == "pull" ]]; then
        local cmd
        if [[ "$sub" == "all" ]]; then
          cmd="$REMOTEDSPATH/dotsync -U $DOTSYNCOPT && $REMOTEDSPATH/dotsync -L $DOTSYNCOPT"
        else
          cmd="$REMOTEDSPATH/dotsync -u $DOTSYNCOPT && $REMOTEDSPATH/dotsync -L $DOTSYNCOPT"
        fi
        DSHOST="$h" ssh $SSHOPT "$addr" "set -e; $cmd"
      elif [[ "$action" == "init" ]]; then
        local init_cmd="set -e; [[ -e $DOTFILES_DIR ]] && mkdir -p $REMOTEBACKUPDIR && mv $DOTFILES_DIR $REMOTEBACKUPDIR.old; [[ -L \$HOME/.ssh ]] && rm -f \$HOME/.ssh; git clone --recursive $ORIGIN \$HOME/$DOTFILES_DIR && $REMOTEDSPATH/dotsync -d $DOTFILES_DIR -I $DOTSYNCOPT && $REMOTEDSPATH/dotsync -d $DOTFILES_DIR -L $DOTSYNCOPT"
        DSHOST="$h" ssh $SSHOPT -t "$addr" "$init_cmd"
      fi
    else
      echo "*** $h is down, skipping git ***"
    fi
  done
}

gitpull() {
  local sub="$1"
  getgitorigin
  git -C "$HOME/$DOTFILES_DIR" pull $GITOPT
  if [[ "$sub" == "all" ]]; then
    git -C "$HOME/$DOTFILES_DIR" submodule $GITSUBOPT sync
    git -C "$HOME/$DOTFILES_DIR" submodule $GITSUBOPT foreach --recursive git fetch
    git -C "$HOME/$DOTFILES_DIR" submodule $GITSUBOPT update --init --recursive
  fi
}

gitcommit() {
  git -C "$HOME/$DOTFILES_DIR" commit -a $GITOPT || echo "*** No changes ***"
}

gitpush() {
  git -C "$HOME/$DOTFILES_DIR" push $GITOPT || echo "*** Push failed ***"
}

initlocal() {
  git -C "$HOME/$DOTFILES_DIR" submodule $GITSUBOPT update --init --recursive
}

validhosttype() {
  local chk="${DSHOST:-$2}"
  [[ -z "$chk" ]] && { echo "*** Host not specified ***"; exit 1; }

  local hk; hk=$("$PYHELPER" normalize_host "$chk")
  # Use get_json to get host info, then jq to check type presence
  local v; v=$("$PYHELPER" get_json "hosts.$hk" "$CONFIG" | jq -e --arg chktype "$1" '
    (.git == $chktype) or (.rsync == $chktype) or ($chktype == "")
  ' 2>/dev/null || echo "")

  [[ -z "$v" ]] && { echo "*** $chk not found for $1 ***"; exit 1; }
}

validhost() {
  local chk="${DSHOST:-$1}"
  [[ -z "$chk" ]] && { echo "*** Host not specified ***"; exit 1; }

  local hk; hk=$("$PYHELPER" normalize_host "$chk")
  local v; v=$("$PYHELPER" get_json "hosts.$hk" "$CONFIG" | jq -e '.' 2>/dev/null || echo "")

  [[ -z "$v" ]] && { echo "*** $chk not in config ***"; exit 1; }
}

gethosts() {
  local type="$1"
  local chk="${DSHOST:-$(hostname -s)}"
  local hosts_json hosts

  if [[ "$type" == "masters" ]]; then
    hosts_json=$("$PYHELPER" get_json "hosts" "$CONFIG")
    hosts=$(echo "$hosts_json" | jq -r '
      to_entries[] |
      select((.value.git != "ANY" and .value.git != "NONE") or
             (.value.rsync != "ANY" and .value.rsync != "NONE")) |
      select(.value.ip != null) | .key
    ' | sed 's/_/./g')
  else
    hosts_json=$("$PYHELPER" get_json "hosts" "$CONFIG")
    hosts=$(echo "$hosts_json" | jq -r --arg type "$type" --arg chk "$chk" '
      to_entries[] |
      select((.value[$type] == "ANY" or .value[$type] == $chk) and
             (.value.ip != null)) |
      .key
    ' | sed 's/_/./g')
  fi

  HOSTS=$(echo "$hosts" | grep -v "^$HOSTNAME$" || echo "")
  $VERBOSE && echo "*** Hosts for $type: ***"$'\n'"$HOSTS"
}


# --- Remote shell execution ---
# --- Remote shell execution ---
shellremote() {
  local list
  if [[ "$1" == "all" ]]; then
    gethosts git
    list="$HOSTS"
  else
    validhosttype ANY "$1"
    list="$1"
  fi

  for h in $list; do
    local addr; addr=$(gethostaddr "$h")
    $VERBOSE && echo "*** Executing on $h ($addr) ***"
    ssh $SSHOPT "$addr" "cd \$HOME/$DOTFILES_DIR && $REMOTE_COMMAND"
  done
}

rsyncremote() {
  local list
  if [[ "$1" == "all" ]]; then
    gethosts rsync
    list="$HOSTS"
  else
    validhosttype rsync "$1"
    list="$1"
  fi

  cd "$HOME/$DOTFILES_DIR" || return
  for h in $list; do
    local addr; addr=$(gethostaddr "$h")
    $VERBOSE && echo "*** Rsyncing to $h ($addr) ***"
    rsync -e "ssh $SSHOPT" -azRp $RSYNCOPT \
      --delete --delete-excluded \
      --exclude-from=.rsyncignore \
      . "$addr:$DOTFILES_DIR"/
  done
  cd - >/dev/null || return
}

removebrokenlinks() {
  [[ -f "$SYMLINK_RECORD" ]] || return
  while IFS= read -r l; do
    local link="${l%% -> *}"
    local target="${l#* -> }"
    [[ ! -e "$target" && -L "$link" ]] && rm -f "$link"
  done < "$SYMLINK_RECORD"
}

allhosts() {
  gitremote all pull "$ALLOPT"
  rsyncremote all push
}

options() {
  (( $# )) || { usage; exit 1; }
  while getopts "haiAH:rILuUPKd:f:vVlc:g:" opt; do
    case $opt in
      h) usage; exit 0 ;;
      H) SERVER=$OPTARG ;;
      K) SSHOPT="-o StrictHostKeyChecking=no" ;;
      r) RSYNC=true ;;
      v) VERBOSE=true; GITOPT="-v"; GITSUBOPT=""; RSYNCOPT="-v"; DOTSYNCOPT="-v" ;;
      V) echo "dotsync $DOTSYNC_VERSION"; exit 0 ;;
      I) ACTION=init ;;
      L) ACTION=link ;;
      u) ACTION=pull ;;
      U) ACTION=pull; UPDATEOPT="all" ;;
      P) ACTION=push ;;
      A) ACTION=all; ALLOPT="all" ;;
      a) ACTION=all ;;
      l) ACTION=list ;;
      d) DOTFILES=$OPTARG ;;
      f) CONFIG=$OPTARG ;;
      c) ACTION=shell; RSYNC=true; REMOTE_COMMAND=$OPTARG ;;
      g) ACTION=shell; REMOTE_COMMAND=$OPTARG ;;
      *) usage; exit 1 ;;
    esac
  done
}

doaction() {
  case $ACTION in
    init)
      [[ -z $SERVER ]] && initlocal || {
        $RSYNC && rsyncremote "$SERVER" init || gitremote "$SERVER" init
      }
      exit
      ;;
    list)
      validhost "$HOSTNAME"
      listconfig
      exit
      ;;
    link)
      validhost "$HOSTNAME"
      symlink
      exit
      ;;
    shell)
      [[ -z "$SERVER" ]] && SERVER=all
      shellremote "$SERVER"
      exit
      ;;
    pull)
      [[ -z $SERVER ]] && gitpull "$UPDATEOPT" || {
        $RSYNC && rsyncremote "$SERVER" push || gitremote "$SERVER" pull "$UPDATEOPT"
      }
      exit
      ;;
    push)
      gitcommit && gitpush
      exit
      ;;
    all)
      allhosts
      ;;
  esac
}

usage() {
cat << EOF

dotsync $DOTSYNC_VERSION - Sync your dotfiles safely

Actions:
  -l          List configured hosts and dotfiles
  -I          Initialise a machine using dotsync
  -L          Symlink available dotfiles into \$HOME
  -u          Update to latest dotfiles (git only)
  -U          Update to latest dotfiles including submodules (git only)
  -P          Push any local changes to the repo (git only)
  -c CMD      Run arbitrary shell command on all known machines
  -g CMD      Run shell command on git-configured hosts

Remote hosts:
  -H HOST     Target host (or ALL)
  -r          Use rsync instead of git for remote operations
  -K          Automatically accept unknown hosts in known_hosts

Update everything:
  -a          Update dotfiles on all known hosts
  -A          Update dotfiles and submodules on all known hosts

Extras:
  -d DIR      Dotfiles directory (default: ~/.dotfiles)
  -f FILE     Config file (default: ~/.dotfiles/.dotsyncrc.toml)
  -v          Verbose output
  -V          Show version
  -h          Show this help message

WARNING: Using -I, -U, -A, or -r can overwrite files on remote hosts. Use with care.

EOF
}

listconfig() {
  echo "dotsync $DOTSYNC_VERSION configuration:"
  echo

  getgitorigin
  [[ -n "$ORIGIN" ]] && echo "Origin Git server: $ORIGIN"
  echo

  for type in masters git rsync; do
    gethosts "$type"
    [[ -n "$HOSTS" ]] && {
      echo "Configured $type hosts:"
      for h in $HOSTS; do
        local hk addr port
        hk=$("$PYHELPER" normalize_host "$h")
        addr=$(tomlq ".hosts.\"$hk\".ip" 2>/dev/null || echo "")
        port=$(tomlq ".hosts.\"$hk\".port" 2>/dev/null || echo "")
        [[ -z "$addr" || "$addr" == "null" ]] && addr="(none)"
        [[ -z "$port" || "$port" == "null" ]] && port=""
        [[ -n "$port" ]] && echo "  $h -> $addr:$port" || echo "  $h -> $addr"
      done
      echo
    }
  done

  getfiles
  [[ -n "$SRCFILES" ]] && {
    echo "Configured dotfiles:"
    while IFS= read -r file; do
      getrealdotfile "$file"
      echo "  $DOTFILE -> $REALFILE"
    done <<< "$SRCFILES"
    echo
  }
}

# --- Entry point ---
checknotroot
options "$@"
getconfig
checkdirs
doaction
