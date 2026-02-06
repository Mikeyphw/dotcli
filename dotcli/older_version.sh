#!/usr/bin/env bash
# dotsync v2.1.1 - Sync dotfiles using Git + JSON config (enhanced)

DOTSYNC_VERSION=2.1.1

# --- Defaults ---
DOTFILES_DIR="${DOTFILES_DIR:-.dotfiles}"
CONFIG="$HOME/.dotfiles/bin/dotsyncrc.json"
BACKUPDIR="$HOME/.backup/${DOTFILES//^\;//}"
GITOPT="-q"
GITSUBOPT="--quiet"
DOTSYNCOPT=""
UPDATEOPT=""
ALLOPT=""
REMOTEDSPATH="$HOME/$DOTFILES_DIR/bin"
REMOTEBACKUPDIR="\$HOME/.backup/${DOTFILES//^\.//}"
SYMLINK_RECORD="$HOME/.dotsync_symlinks"
TERMUX_HOSTNAME="termux"
RSYNC_MAPPING="$HOME/.dotfiles/bin/rsync_files.json"
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
BLUE='\033[0;34m'
MAGENTA='\033[0;35m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color
TMPDIR="${TMPDIR:-/tmp}"

# Script directory for local hosts.json
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOSTS_JSON="$SCRIPT_DIR/hosts.json"

# Predetermined hosts to skip for -P and -U actions (expand as needed)
SKIP_HOSTS=("chroot" "manjaro")

# Default SSH options
SSHOPT=""

trap exit SIGINT

VERBOSE=false
SERVER=""
CLEAN=false

# --- Helpers ---
PYHELPER="$HOME/$DOTFILES_DIR/bin/json_helper.py"

jsonq() { "$PYHELPER" get_value "$1" "$CONFIG"; }
jsonjson() { "$PYHELPER" get_json "$1" "$CONFIG"; }
normalize_host() { "$PYHELPER" normalize_host "$1"; }
checknotroot() { [[ $USER == "root" ]] && { echo -e "${RED}Error:${NC} Not running as root"; exit 1; } }

# Function to check if a host should be skipped
is_skipped_host() {
  local host="$1"
  for skip in "${SKIP_HOSTS[@]}"; do
    if [[ "$host" == "$skip" ]] || [[ "$host" =~ ^${skip} ]] || [[ "$host" =~ ${skip}$ ]]; then
      return 0
    fi
  done
  return 1
}

# New functions to get host connection details from hosts.json
gethostconn() {
  local host="$1"
  local user=$("$PYHELPER" get_host_field "$host" user "$HOSTS_JSON")
  local ip=$("$PYHELPER" get_host_field "$host" ip "$HOSTS_JSON")
  user=${user:-}
  if [[ -n "$user" && "$user" != "null" && "$user" != "" ]]; then
    echo "${user}@${ip}"
  else
    echo "${ip}"
  fi
}

gethostport() {
  local host="$1"
  local port=$("$PYHELPER" get_host_field "$host" port "$HOSTS_JSON")
  echo "${port:-22}"
}

gethostaddr() {
  # Legacy function: returns ip:port (without user) for backward compatibility where splitting is used
  local host="$1"
  local ip=$("$PYHELPER" get_host_field "$host" ip "$HOSTS_JSON")
  local port=$(gethostport "$host")
  echo "$ip:$port"
}

# Extract IP from connection string (for places needing just the IP)
gethostip() {
  local host="$1"
  local conn=$(gethostconn "$host")
  if [[ "$conn" == *'@'* ]]; then
    echo "${conn#*@}"
  else
    echo "$conn"
  fi
}

copy_local_to_repo() {
  local host_key="${1:-$HOSTNAME}"
  "$PYHELPER" copy_local_to_repo "$RSYNC_MAPPING" "$host_key" "$HOME" "$HOME/$DOTFILES_DIR" $([ "$VERBOSE" = true ] && echo "--verbose")
}

copy_repo_to_local() {
  local host_key="${1:-$HOSTNAME}"
  "$PYHELPER" copy_repo_to_local "$RSYNC_MAPPING" "$host_key" "$HOME/$DOTFILES_DIR" "$HOME" $([ "$VERBOSE" = true ] && echo "--verbose")
}
# --- Config & dotfiles ---
getconfig() {
  [[ ! -s "$CONFIG" ]] && { echo -e "${RED}Error:${NC} $CONFIG doesn't exist"; exit 1; }
  local dir
  dir=$(jsonq dotfiles_dir)
  [[ -n "$dir" ]] && {
    DOTFILES="$dir"
    local norm_dir
    norm_dir=$("$PYHELPER" normalize_host "$DOTFILES")
    BACKUPDIR="$HOME/.backup/$norm_dir"
    REMOTEDSPATH="$DOTFILES_DIR/dotsync/bin"
    REMOTEBACKUPDIR="$HOME/.backup/$norm_dir"
  }
}

checkdirs() {
  [[ ! -d "$HOME/$DOTFILES_DIR" && "$ACTION" != "init" ]] && { echo -e "${RED}Error:${NC} $HOME/$DOTFILES_DIR doesn't exist, run dotsync -I"; exit 1; }
  [[ ! -e "$BACKUPDIR" ]] && mkdir -p "$BACKUPDIR"
}

getfiles() {
  local chk="$HOSTNAME"
  local host_key
  host_key=$("$PYHELPER" normalize_host "$chk")
  SRCFILES=$("$PYHELPER" get_files_lines "$host_key" "$HOSTS_JSON")  # Changed to HOSTS_JSON assuming it includes dotfiles list
  [[ -z "$SRCFILES" ]] && { echo -e "${YELLOW}Warning:${NC} No dotfiles found in $HOSTS_JSON"; exit 1; }
}

getrealdotfile() {
  local input="$1"
  SRCFILE="${input%%:*}"
  DSTFILE="${input#*:}"
  [[ "$SRCFILE" == "$DSTFILE" ]] && DSTFILE="$(basename "$SRCFILE")"
  DSTFILE="${DSTFILE//\/d./\/.}"
  DSTFILE="${DSTFILE/#d./.}"

  local REALFILE=""
  local host_variants=("localhost" "$HOSTNAME" "$DOMAIN")
  for v in "${host_variants[@]}"; do
    [[ -z "$v" ]] && continue
    local norm_v
    norm_v=$("$PYHELPER" normalize_host "$v")
    local candidate="$HOME/$DOTFILES_DIR/$SRCFILE.d/$norm_v"
    [[ -e "$candidate" ]] && { REALFILE="$candidate"; break; }
  done
  [[ -z "$REALFILE" ]] && REALFILE="$HOME/$DOTFILES_DIR/$SRCFILE"

  [[ "$REALFILE" == "$HOME/"* && "$DSTFILE" == *.sh ]] && DSTFILE="${DSTFILE%.sh}"

  DOTFILE="$HOME/$DSTFILE"
  DOTFILE_DIR="$(dirname "$DOTFILE")"
}

symlink() {
  # Clean existing symlinks listed in the record file
  if [[ -f "$SYMLINK_RECORD" ]]; then
    while IFS= read -r link; do
      # Skip comment lines or empty lines
      [[ "$link" =~ ^#.*$ || -z "$link" ]] && continue
      if [[ -L "$link" ]]; then
        rm -f "$link"
        $VERBOSE && echo -e "${MAGENTA}Removed old symlink:${NC} $link"
      fi
    done < "$SYMLINK_RECORD"
  fi

  # Now create new symlinks and generate fresh record file
  local hostname="$HOSTNAME"
  local dotfiles_dir="$HOME/$DOTFILES_DIR"
  local backup_dir="$BACKUPDIR"
  local symlink_record="$SYMLINK_RECORD"
  "$PYHELPER" symlink_dotfiles "$CONFIG" "$hostname" "$dotfiles_dir" "$backup_dir" "$symlink_record" $([ "$VERBOSE" = true ] && echo "--verbose")
}

# --- Git ---
termux_trigger() {
    local host="$1"
    local conn=$(gethostconn "$host")
    local port=$(gethostport "$host")
    local addr=$(gethostip "$host")
    local TRIGGER_OUT="$TMPDIR/trigger.out"
    timeout 3s "$HOME/.dotfiles/common/bin/send_command" "termux-wake-lock && sshd && exit 0" > "$TRIGGER_OUT"
    local trigger_pid=$!
    sleep 1

    if grep -q "Trigger sent" "$TRIGGER_OUT"; then
        kill "$trigger_pid" 2>/dev/null || true
        for i in {1..30}; do
            sleep 1
            if ssh -p "$port" $SSHOPT "$conn" date >/dev/null 2>&1; then
                return 0
            fi
        done
        return 1
    else
        kill "$trigger_pid" 2>/dev/null || true
        return 1
    fi
    rm -f "$TRIGGER_OUT"
}

# Helper functions
is_termux_host() {
  [[ "$1" == "$TERMUX_HOSTNAME" ]]
}

is_chroot_host() {
  [[ "$1" == *chroot* ]]
}

is_termux_related_host() {
  local host="$1"
  is_termux_host "$host" || is_chroot_host "$host"
}
run_remote_action() {
    local host="$1"
    local action="$2"

    local conn=$(gethostconn "$host")
    local port=$(gethostport "$host")
    local addr=$(gethostip "$host")
    local remote_home=$("$PYHELPER" get_host_field "$host" home "$HOSTS_JSON")
    remote_home=${remote_home:-/home/mike}

    local termux_host=false
    local chroot_host=false
    if is_termux_host "$host"; then
        termux_host=true
    fi
    if is_chroot_host "$host" || [[ "$host" == "manjaro" ]]; then
        chroot_host=true
    fi

    echo -e "${CYAN}🔄 Rsyncing repo with $host...${NC}"
    rsync -azc -e "ssh -p $port" "$HOME/$DOTFILES_DIR/" "$conn:$remote_home/$DOTFILES_DIR/"

    echo -e "${CYAN}⚙️ Running dotsync -L --update on $host...${NC}"
    local run_cmd="cd $remote_home/$DOTFILES_DIR && dotsync -L --update $DOTSYNCOPT"

    if $chroot_host; then
        local chroot_path=$("$PYHELPER" get_host_field "$host" chroot_path "$HOSTS_JSON")
        chroot_path=${chroot_path:-/data/local/tmp/chrootubuntu/home/mike}
        run_cmd="su -c /data/local/tmp/start.sh -c 'cd $chroot_path/$DOTFILES_DIR && dotsync -L --update $DOTSYNCOPT'"
    fi

    if ! ssh -p "$port" $SSHOPT "$conn" "$run_cmd"; then
        if is_termux_related_host "$host"; then
            echo -e "${YELLOW}Host $host appears down, attempting Termux trigger...${NC}"
            if termux_trigger "$host"; then
                echo -e "${GREEN}Host $host woke up, retrying...${NC}"
                ssh -p "$port" $SSHOPT "$conn" "$run_cmd"
            else
                echo -e "${RED}Failed to wake Termux host $host${NC}"
            fi
        else
            echo -e "${YELLOW}Host $host unreachable, skipping.${NC}"
        fi
    fi
}

#run_remote_action() {
#    local host="$1"
#    local action="$2"
#
#    local conn=$(gethostconn "$host")
#    local port=$(gethostport "$host")
#    local addr=$(gethostip "$host")
#    local remote_home=$("$PYHELPER" get_host_field "$host" home "$HOSTS_JSON")
#    remote_home=${remote_home:-/home/mike}
#
#    local local_bin="$HOME/.dotfiles/bin"
#    local remote_tmp="$TMPDIR/dtf"
#
#    local termux_host=false
#    local chroot_host=false
#        termux_host=true
#        remote_tmp=/data/data/com.termux/files/usr/tmp
#    fi
#    if is_chroot_host "$host" || $host == "manjaro"; then
#        chroot_host=true
#    fi
#
#    echo -e "${CYAN}Syncing dotsync script to $host ($conn:$port)...${NC}"
#
#    if $chroot_host; then
#        # For chroot hosts: copy to chroot tmp folder using sudo inside Termux
#        local chroot_path=$("$PYHELPER" get_host_field "$host" chroot_path "$HOSTS_JSON")
#        chroot_path=${chroot_path:-/data/local/tmp/chrootubuntu/home/mike}
#        local remote_chroot_tmp="$chroot_path/tmp/dtf"
#        ssh -p "$port" $SSHOPT "$conn" "mkdir -p $TMPDIR/dtf"
#        rsync -azc -e "ssh -p $port" "$local_bin/" "$conn:$TMPDIR/dtf/"
#        ssh -p "$port" $SSHOPT "$conn" "sudo mkdir -p $remote_chroot_tmp && sudo cp -r $TMPDIR/dtf/* $remote_chroot_tmp/"
#    else
#        # Normal copy to remote tmp folder
#        ssh -p "$port" $SSHOPT "$conn" "mkdir -p $remote_tmp"
#        rsync -azc -e "ssh -p $port" "$local_bin/" "$conn:$remote_tmp/"
#    fi
#
#    # Map action to option
#    local opt=""
#    if [[ "$action" == "pull" ]]; then
#        opt="-u"
#    elif [[ "$action" == "push" ]]; then
#        opt="-p"
#    else
#        opt="-${action:0:1}"
#    fi
#
#    echo -e "${CYAN}Running dotsync $action on $host ($addr)...${NC}"
#
#    local run_cmd=""
#    if $chroot_host; then
#        local chroot_path=$("$PYHELPER" get_host_field "$host" chroot_path "$HOSTS_JSON")
#        chroot_path=${chroot_path:-/data/local/tmp/chrootubuntu/home/mike}
#        run_cmd="su -c /data/local/tmp/start.sh -c '$chroot_path/tmp/dtf/dotsync $opt $DOTSYNCOPT'"
#    else
#        run_cmd="bash -c '$remote_tmp/dotsync $opt $DOTSYNCOPT'"
#    fi
#
#    if ! ssh -p "$port" $SSHOPT "$conn" "$run_cmd"; then
#        if is_termux_related_host "$host"; then
#            echo -e "${YELLOW}Host $host appears down, attempting Termux trigger...${NC}"
#            if termux_trigger "$host"; then
#                echo -e "${GREEN}Termux host $host woke up, retrying remote action...${NC}"
#                ssh -p "$port" $SSHOPT "$conn" "$run_cmd"
#            else
#                echo -e "${RED}Failed to wake Termux host $host, skipping.${NC}"
#            fi
#        else
#            echo -e "${YELLOW}Host $host unreachable, skipping.${NC}"
#        fi
#    fi
#
#    # Cleanup temp folder on remote
#    if $chroot_host; then
#        ssh -p "$port" $SSHOPT "$conn" "sudo rm -rf $chroot_path/tmp/dtf"
#        ssh -p "$port" $SSHOPT "$conn" "rm -rf $TMPDIR/dtf"
#    else
#        ssh -p "$port" $SSHOPT "$conn" "rm -rf $remote_tmp"
#    fi
#}

shellremote() {
    local list
    if [[ "$1" == "all" ]]; then gethosts git; list="$HOSTS"; else validhosttype ANY "$1"; list="$1"; fi
    for h in $list; do
        local conn=$(gethostconn "$h")
        local port=$(gethostport "$h")
        local addr=$(gethostip "$h")

        $VERBOSE && echo -e "${BLUE}Executing on $h ($conn)${NC}"

        local termux_host=false
        local chroot_host=false
        if is_termux_host "$h"; then
            termux_host=true
        fi
        if is_chroot_host "$h"; then
            chroot_host=true
        fi

        local remote_cmd=""
        if $chroot_host; then
            remote_cmd="su -c /data/local/tmp/start.sh -c 'cd \$HOME/$DOTFILES_DIR && $REMOTE_COMMAND'"
        else
            remote_cmd="cd \$HOME/$DOTFILES_DIR && $REMOTE_COMMAND"
        fi

        if ssh -p "$port" $SSHOPT "$conn" "$remote_cmd"; then
            continue
        else
            if is_termux_related_host "$h"; then
                echo -e "${YELLOW}Host $h appears down, attempting Termux trigger...${NC}"
                if termux_trigger "$h"; then
                    echo -e "${GREEN}Termux host $h woke up, retrying shell command...${NC}"
                    ssh -p "$port" $SSHOPT "$conn" "$remote_cmd"
                else
                    echo -e "${RED}Failed to wake Termux host $h, skipping.${NC}"
                fi
            else
                echo -e "${YELLOW}Host $h unreachable, skipping.${NC}"
            fi
        fi
    done
}

ssh_check_with_trigger() {
    local host="$1"
    local conn=$(gethostconn "$host")
    local port=$(gethostport "$host")
    local addr=$(gethostip "$host")

    if ssh -p "$port" $SSHOPT -o ConnectTimeout=2 "$conn" date >/dev/null 2>&1; then
        return 0
    else
        if is_termux_related_host "$host"; then
            if termux_trigger "$host"; then
                if ssh -p "$port" $SSHOPT -o ConnectTimeout=2 "$conn" date >/dev/null 2>&1; then
                    return 0
                fi
            fi
        fi
        return 1
    fi
}

gitremote() {
  getgitorigin
  local target="$1" action="$2" hosts
  if [[ "$target" == "all" ]]; then gethosts git; hosts="$HOSTS"; else validhosttype git "$target"; hosts="$target"; fi
  for h in $hosts; do
    local conn=$(gethostconn "$h")
    local port=$(gethostport "$h")
    local addr=$(gethostip "$h")

    local termux_host=false
    local chroot_host=false
    if is_termux_host "$h"; then
        termux_host=true
    fi
    if is_chroot_host "$h"; then
        chroot_host=true
    fi

    if ssh_check_with_trigger "$h"; then
      if [[ "$action" == "pull" ]]; then
        local cmd="
          set -e
          cd \$HOME/$DOTFILES_DIR
          if ! git diff --quiet || ! git diff --cached --quiet; then
            echo -e \"${YELLOW}⚠️ Local changes detected — stashing before sync${NC}\"
            git stash push -m 'Auto-stash before sync'
          fi
          git fetch --quiet
          local_head=\$(git rev-parse HEAD)
          remote_head=\$(git rev-parse origin/main)
          if [[ \"\$local_head\" != \"\$remote_head\" ]]; then
            echo -e \"${BLUE}🔄 Remote changes detected — resetting local copy${NC}\"
            git reset --hard origin/main --quiet
            echo -e \"${GREEN}✅ Local copy updated${NC}\"
          else
            echo -e \"${GREEN}ℹ️ Local copy already up to date${NC}\"
          fi
          if git stash list | grep -q 'Auto-stash before sync'; then
            echo -e \"${BLUE}📦 Reapplying stashed changes...${NC}\"
            if ! git stash pop; then
              echo -e \"${RED}❌ Conflict during stash pop — manual resolution required${NC}\"
              exit 1
            fi
            echo -e \"${GREEN}✅ Stash reapplied successfully${NC}\"
          fi
          $REMOTEDSPATH/dotsync -L $DOTSYNCOPT
        "

        if $chroot_host; then
            local chroot_path=$("$PYHELPER" get_host_field "$h" chroot_path "$HOSTS_JSON")
            chroot_path=${chroot_path:-/data/local/tmp/chrootubuntu/home/mike}
            ssh -p "$port" $SSHOPT "$conn" "su -c /data/local/tmp/start.sh -c \"$cmd\""
        else
            ssh -p "$port" $SSHOPT "$conn" "bash -c '$cmd'"
        fi
      elif [[ "$action" == "init" ]]; then
        local init_cmd="
          set -e
          [[ -e $DOTFILES_DIR ]] && mkdir -p $REMOTEBACKUPDIR && mv $DOTFILES_DIR $REMOTEBACKUPDIR.old
          [[ -L \$HOME/.ssh ]] && rm -f \$HOME/.ssh
          git clone --recursive $ORIGIN \$HOME/$DOTFILES_DIR
          $REMOTEDSPATH/dotsync -d $DOTFILES_DIR -I $DOTSYNCOPT
          $REMOTEDSPATH/dotsync -d $DOTFILES_DIR -L $DOTSYNCOPT
        "
        if $chroot_host; then
            local chroot_path=$("$PYHELPER" get_host_field "$h" chroot_path "$HOSTS_JSON")
            chroot_path=${chroot_path:-/data/local/tmp/chrootubuntu/home/mike}
            ssh -p "$port" $SSHOPT -t "$conn" "su -c /data/local/tmp/start.sh -c \"$init_cmd\""
        else
            ssh -p "$port" $SSHOPT -t "$conn" "bash -c '$init_cmd'"
        fi
      fi
    else
      echo -e "${YELLOW}Warning:${NC} Host ${BLUE}$h${NC} is down, skipping git operations."
    fi
  done
}

getgitorigin() { ORIGIN=$( [[ -d "$HOME/$DOTFILES_DIR/.git" ]] && git -C "$HOME/$DOTFILES_DIR" config --get remote.origin.url || echo "" ); }

gitpull() {
  local sub="$1"
  getgitorigin

  # Commit local changes before pulling
  if ! git -C "$HOME/$DOTFILES_DIR" diff --quiet || ! git -C "$HOME/$DOTFILES_DIR" diff --cached --quiet; then
    echo -e "${YELLOW}⚠️ Local changes detected — committing before pull${NC}"
    gitcommit "Auto-commit before git pull"
  fi

  if ! git -C "$HOME/$DOTFILES_DIR" pull --rebase $GITOPT; then
    echo -e "${RED}Error:${NC} Git pull failed."
    return 1
  fi

  if [[ "$sub" == "all" ]]; then
    git -C "$HOME/$DOTFILES_DIR" submodule $GITSUBOPT sync
    git -C "$HOME/$DOTFILES_DIR" submodule $GITSUBOPT foreach --recursive git fetch
    git -C "$HOME/$DOTFILES_DIR" submodule $GITSUBOPT update --init --recursive
  fi

  # Copy files from repo folder back to local paths after pulling
  copy_repo_to_local "$HOSTNAME"

  echo -e "${GREEN}✅ Git pull completed${NC}"
}

gitcommit() {
  git -C "$HOME/$DOTFILES_DIR" add -A
  if git -C "$HOME/$DOTFILES_DIR" diff --cached --quiet; then echo -e "${YELLOW}ℹ️ No changes to commit${NC}"; return 0; fi
  local msg="${1:-"Update dotfiles"}"
  git -C "$HOME/$DOTFILES_DIR" commit -m "$msg" $GITOPT && echo -e "${GREEN}✅ Committed: '$msg'${NC}" || echo -e "${RED}❌ Commit failed${NC}"
}

gitpush() { git -C "$HOME/$DOTFILES_DIR" push $GITOPT && echo -e "${GREEN}✅ Pushed to remote${NC}" || { echo -e "${RED}❌ Push failed — pull first${NC}"; return 1; }; }

initlocal() { git -C "$HOME/$DOTFILES_DIR" submodule $GITSUBOPT update --init --recursive; }

validhosttype() {
  local chk="$HOSTNAME"
  [[ -z "$chk" ]] && { echo "*** Host not specified ***"; exit 1; }
  local hk; hk=$("$PYHELPER" normalize_host "$chk")
  local v; v=$("$PYHELPER" get_json "hosts.$hk" "$HOSTS_JSON" | jq -e --arg chktype "$1" '(.git == $chktype) or ($chktype == "")' 2>/dev/null || echo "")
  [[ -z "$v" ]] && { echo "*** $chk not found for $1 ***"; exit 1; }
}

validhost() {
  local chk="$HOSTNAME"
  [[ -z "$chk" ]] && { echo "*** Host not specified ***"; exit 1; }
  local hk; hk=$("$PYHELPER" normalize_host "$chk")
  local v; v=$("$PYHELPER" get_json "hosts.$hk" "$HOSTS_JSON" | jq -e '.' 2>/dev/null || echo "")
  [[ -z "$v" ]] && { echo "*** $chk not in config ***"; exit 1; }
}

gethosts() {
  local type="$1"
  local chk="$HOSTNAME"
  HOSTS=$("$PYHELPER" get_hosts_list "$type" "$chk" "$HOSTS_JSON" | grep -v "^$HOSTNAME$" || echo "")
  $VERBOSE && echo -e "${CYAN}*** Hosts for $type: ***${NC}"$'\n'"$HOSTS"
}

allhosts() { gitremote all pull "$ALLOPT"; }

# --- Build ---
BUILD_FLAGS=""
run_build() {
  local script_dir
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  local build_script="$script_dir/build.py"
  [[ ! -x "$build_script" && ! -f "$build_script" ]] && { echo -e "${RED}Error:${NC} build.py not found in $script_dir"; exit 1; }
  python3 "$build_script" $BUILD_FLAGS
}

checkupdate() {
  getgitorigin
  git -C "$HOME/$DOTFILES_DIR" fetch --quiet

  # Determine remote branch name (default to origin/main)
  remote_branch="origin/main"
  remote_head_branch=$(git -C "$HOME/$DOTFILES_DIR" symbolic-ref refs/remotes/origin/HEAD 2>/dev/null)
  if [[ -n "$remote_head_branch" ]]; then
    remote_branch="$remote_head_branch"
  fi

  local_head=$(git -C "$HOME/$DOTFILES_DIR" rev-parse HEAD)
  remote_head=$(git -C "$HOME/$DOTFILES_DIR" rev-parse "$remote_branch")

  if [[ "$local_head" == "$remote_head" ]]; then
    echo -e "${GREEN}✅ Local repository is up to date with remote.${NC}"
    exit 0
  elif git -C "$HOME/$DOTFILES_DIR" merge-base --is-ancestor "$local_head" "$remote_head"; then
    echo -e "${RED}Error:${NC} Local repository is behind remote."
    exit 1
  elif git -C "$HOME/$DOTFILES_DIR" merge-base --is-ancestor "$remote_head" "$local_head"; then
    echo -e "${YELLOW}Warning:${NC} Local repository is ahead of remote."
    exit 0
  else
    echo -e "${RED}Error:${NC} Local and remote repositories have diverged."
    exit 1
  fi
}

push() {
  getgitorigin
  git -C "$HOME/$DOTFILES_DIR" fetch --quiet

  remote_branch="origin/main"
  remote_head_branch=$(git -C "$HOME/$DOTFILES_DIR" symbolic-ref refs/remotes/origin/HEAD 2>/dev/null)
  if [[ -n "$remote_head_branch" ]]; then
    remote_branch="$remote_head_branch"
  fi

  local_head=$(git -C "$HOME/$DOTFILES_DIR" rev-parse HEAD)
  remote_head=$(git -C "$HOME/$DOTFILES_DIR" rev-parse "$remote_branch")

  if [[ "$local_head" == "$remote_head" ]]; then
    echo -e "${GREEN}✅ Local repository is up to date with remote.${NC}"
  elif git -C "$HOME/$DOTFILES_DIR" merge-base --is-ancestor "$local_head" "$remote_head"; then
    echo -e "${YELLOW}⚠️ Local repository is behind remote, pulling first...${NC}"

    # Check for unstaged or staged changes
    if ! git -C "$HOME/$DOTFILES_DIR" diff --quiet || ! git -C "$HOME/$DOTFILES_DIR" diff --cached --quiet; then
      echo -e "${YELLOW}⚠️ Local changes detected — committing before pull${NC}"
      gitcommit "Auto-commit before git pull"
    fi

    # Abort any ongoing rebase to avoid conflicts
    git -C "$HOME/$DOTFILES_DIR" rebase --abort 2>/dev/null || true

    if ! git -C "$HOME/$DOTFILES_DIR" pull --rebase $GITOPT; then
      echo -e "${YELLOW}⚠️ Pull with rebase failed, trying stash and pull...${NC}"
      git -C "$HOME/$DOTFILES_DIR" stash push -m "Auto-stash before pull"
      if ! git -C "$HOME/$DOTFILES_DIR" pull --rebase $GITOPT; then
        echo -e "${RED}Error:${NC} Git pull failed even after stashing, aborting push."
        git -C "$HOME/$DOTFILES_DIR" stash pop # try to reapply stash
        exit 1
      fi
      echo -e "${GREEN}✅ Pull succeeded after stashing${NC}"
      git -C "$HOME/$DOTFILES_DIR" stash pop || echo -e "${YELLOW}Warning: Could not reapply stash cleanly, manual resolution needed.${NC}"
    fi
  else
    echo -e "${YELLOW}⚠️ Local repository is ahead of remote or diverged.${NC}"
  fi
  copy_local_to_repo "$HOSTNAME"
  gitcommit && gitpush
}

# --- CLI ---
options() {
  (( $# )) || { usage; exit 1; }
  while getopts "haiAH:IL::uUPKdf:vVlc:B:Xp" opt; do
    case $opt in
      h) usage; exit 0 ;;
      H) SERVER=$OPTARG ;;
      K) SSHOPT="-o StrictHostKeyChecking=no" ;;
      v) VERBOSE=true; GITOPT="-v"; GITSUBOPT=""; DOTSYNCOPT="-v" ;;
      V) echo "dotsync $DOTSYNC_VERSION"; exit 0 ;;
      I) ACTION=init ;;
      L) ACTION=link; BUILD_FLAGS=$OPTARG ;;
      U) ACTION=pull; UPDATEOPT="all" ;;
      u) ACTION=pull ;;
      p) ACTION=push ;;
      P) ACTION=push ;;
      A) ACTION=all; ALLOPT="all" ;;
      a) ACTION=all ;;
      l) ACTION=list ;;
      d) DOTFILES=$OPTARG ;;
      f) CONFIG=$OPTARG ;;
      X) ACTION=checkupdate ;;
      c|g) ACTION=shell; REMOTE_COMMAND=$OPTARG ;;
      B) ACTION=build; BUILD_FLAGS=$OPTARG ;;
      *) usage; exit 1 ;;
    esac
  done
}

doaction() {
  case $ACTION in
    init)
      [[ -z $SERVER ]] && initlocal || gitremote "$SERVER" init
      exit
      ;;
    list)
      validhost "$HOSTNAME"
      listconfig
      exit
      ;;
    link)
      validhost "$HOSTNAME"
      run_build
      [[ $? -ne 0 ]] && { echo -e "${RED}*** build.py failed, aborting link ***${NC}"; exit 1; }
      symlink
      exit
      ;;
    shell)
      [[ -z "$SERVER" ]] && SERVER=all
      shellremote "$SERVER"
      exit
      ;;
    pull)
      gethosts git
      LOCALHOST=$HOSTNAME

      if [[ "$UPDATEOPT" == "all" ]]; then
        # -U: others push, then local pulls
        for h in $HOSTS; do
          if is_skipped_host "$h"; then
            echo -e "${YELLOW}Skipping predetermined host: $h${NC}"
            continue
          fi
          [[ "$h" =~ ^chroot ]] && {
            echo -e "${YELLOW}Skipping non-remote host: $h${NC}"
            continue
          }
          if [[ "$h" != "$LOCALHOST" ]]; then
            echo "Pushing remote host: $h"
            run_remote_action "$h" "push"
          fi
        done

        echo "Updating local host: $LOCALHOST"
        gitpull "$UPDATEOPT"
      else
        # Original pull behavior (-u)
        for h in $HOSTS; do
          if is_skipped_host "$h"; then
            echo -e "${YELLOW}Skipping predetermined host: $h${NC}"
            continue
          fi
          [[ "$h" =~ ^chroot ]] && {
            echo -e "${YELLOW}Skipping non-remote host: $h${NC}"
            continue
          }
          if [[ "$h" == "$LOCALHOST" ]]; then
            echo "Updating local host: $h"
            gitpull "$UPDATEOPT"
          else
            echo "Updating remote host: $h"
            run_remote_action "$h" "pull"
          fi
        done
      fi
      exit
      ;;
    push)
      # -p/-P: local push, then others pull (skipping predetermined for -P, but since -p/-P both set to push, apply skip only if UPDATEOPT=="all" or flag; here unified)
      gethosts git
      LOCALHOST=$HOSTNAME

      echo "Pushing local host: $LOCALHOST"
      push

      # Skip remotes if this is local-only (-p), or apply skips for full (-P)
      if [[ "$1" != "-p" ]]; then  # Assuming -P is full; adjust if needed via flag
        for h in $HOSTS; do
          if is_skipped_host "$h"; then
            echo -e "${YELLOW}Skipping predetermined host: $h${NC}"
            continue
          fi
          [[ "$h" =~ ^chroot ]] && {
            echo -e "${YELLOW}Skipping non-remote host: $h${NC}"
            continue
          }
          if [[ "$h" != "$LOCALHOST" ]]; then
            echo "Updating remote host: $h"
            run_remote_action "$h" "pull"
          fi
        done
      fi
      exit
      ;;
    all)
      allhosts
      exit
      ;;
    build)
      run_build
      exit
      ;;
    checkupdate)
      checkupdate
      ;;
    *)
      echo -e "${RED}Error:${NC} Unknown action: $ACTION"
      usage
      exit 1
      ;;
  esac
}

usage() {
  echo -e "${CYAN}dotsync $DOTSYNC_VERSION - Sync your dotfiles safely${NC}\n"

  echo -e "${GREEN}Actions:${NC}"
  echo -e "  ${YELLOW}-l${NC}          List configured hosts and dotfiles"
  echo -e "  ${YELLOW}-I${NC}          Initialise a machine using dotsync"
  echo -e "  ${YELLOW}-L${NC}          Symlink available dotfiles into \$HOME"
  echo -e "  ${YELLOW}-C${NC}          Clean broken symlinks"
  echo -e "  ${YELLOW}-u${NC}          Update to latest dotfiles (git only)"
  echo -e "  ${YELLOW}-U${NC}          Update to latest dotfiles including submodules (git only)"
  echo -e "  ${YELLOW}-P${NC}          Push any local changes to the repo (git only)"
  echo -e "  ${YELLOW}-c CMD${NC}      Run arbitrary shell command on all known machines"
  echo -e "  ${YELLOW}-g CMD${NC}      Run shell command on git-configured hosts\n"

  echo -e "${GREEN}Remote hosts:${NC}"
  echo -e "  ${YELLOW}-H HOST${NC}     Target host (or ALL)"
  echo -e "  ${YELLOW}-K${NC}          Automatically accept unknown hosts in known_hosts\n"

  echo -e "${GREEN}Update everything:${NC}"
  echo -e "  ${YELLOW}-a${NC}          Update dotfiles on all known hosts"
  echo -e "  ${YELLOW}-A${NC}          Update dotfiles and submodules on all known hosts\n"

  echo -e "${GREEN}Extras:${NC}"
  echo -e "  ${YELLOW}-d DIR${NC}      Dotfiles directory (default: ~/.dotfiles)"
  echo -e "  ${YELLOW}-f FILE${NC}     Config file (default: ~/.dotfiles/.dotsyncrc.json)"
  echo -e "  ${YELLOW}-v${NC}          Verbose output"
  echo -e "  ${YELLOW}-V${NC}          Show version"
  echo -e "  ${YELLOW}-h${NC}          Show this help message\n"

  echo -e "${RED}WARNING:${NC} Using -I, -U, -A can overwrite files on remote hosts. Use with care."
}

listconfig() {
  echo -e "${CYAN}dotsync $DOTSYNC_VERSION configuration:${NC}\n"

  getgitorigin
  [[ -n "$ORIGIN" ]] && echo -e "${GREEN}Origin Git server:${NC} $ORIGIN\n"

  echo -e "${GREEN}Configured git hosts:${NC}"
  gethosts "git"
  if [[ -n "$HOSTS" ]]; then
    for h in $HOSTS; do
      if [[ "$h" == "$HOSTNAME" ]]; then
        echo -e "  ${YELLOW}$h${NC} ${CYAN}(current)${NC}"
      else
        echo -e "  ${YELLOW}$h${NC}"
      fi
    done
    echo -e "  ${YELLOW}$HOSTNAME${NC} ${CYAN}(current)${NC}"
    echo
  fi

  echo -e "${GREEN}Configured dotfiles (from rsync mapping):${NC}"
  MAPPINGS=$("$PYHELPER" extract_mapping "$RSYNC_MAPPING" "$HOSTNAME")
  while IFS= read -r line; do
    [[ -z "$line" || "$line" == "null" ]] && continue
    IFS=':' read -r src dst <<< "$line"
    [[ -z "$dst" || "$dst" == "null" ]] && dst="(none)"
    src_path="\$DOTFILES/$src"
    if [[ "$dst" == "(none)" ]]; then
      dst_path="${RED}(none)${NC}"
    else
      dst_path="\$HOME/$dst"
    fi
    echo -e "  ${YELLOW}${src_path}${NC} -> ${CYAN}${dst_path}${NC}"
  done <<< "$MAPPINGS"
  echo

  getfiles
  if [[ -n "$SRCFILES" ]]; then
    echo -e "${GREEN}Configured dotfiles (from config):${NC}"
    while IFS= read -r file; do
      getrealdotfile "$file"
      IFS=':' read -r src dst <<< "$file"
      [[ -z "$dst" || "$dst" == "None" || "$dst" == "null" ]] && dst="(none)"
      src_path="\$DOTFILES/$src"
      if [[ "$dst" == "(none)" ]]; then
        dst_path="${RED}(none)${NC}"
      else
        dst_path="\$HOME/$dst"
      fi
      echo -e "  ${YELLOW}${src_path}${NC} -> ${CYAN}${dst_path}${NC}"
    done <<< "$SRCFILES"
    echo
  fi
}

# --- Entry point ---
checknotroot
options "$@"
getconfig
checkdirs
doaction