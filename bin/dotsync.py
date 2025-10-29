#!/usr/bin/env python3
# dotsync v2.1.1 - Sync dotfiles using Git + JSON config (enhanced) - Python version

import os
import sys
import json
import subprocess
import argparse
import tempfile
import time
import shutil
import socket
from pathlib import Path

DOTSYNC_VERSION = "2.1.1"

# --- Defaults ---
DOTFILES_DIR = os.getenv("DOTFILES_DIR", ".dotfiles")
CONFIG_PATH = os.path.expanduser("~/.dotfiles/bin/dotsyncrc.json")
BACKUPDIR = os.path.expanduser("~/.backup/" + DOTFILES_DIR.lstrip("."))
GITOPT = ["-q"]
GITSUBOPT = ["--quiet"]
DOTSYNCOPT = []
UPDATEOPT = ""
ALLOPT = ""
REMOTEDSPATH = f"$HOME/{DOTFILES_DIR}/bin"
REMOTEBACKUPDIR = f"$HOME/.backup/{DOTFILES_DIR.lstrip('.')}"
SYMLINK_RECORD = os.path.expanduser("~/.dotsync_symlinks")
TERMUX_HOSTNAME = "termux"
RSYNC_MAPPING_PATH = os.path.expanduser("~/.dotfiles/bin/rsync_files.json")
RED = '\033[0;31m'
GREEN = '\033[0;32m'
YELLOW = '\033[0;33m'
BLUE = '\033[0;34m'
MAGENTA = '\033[0;35m'
CYAN = '\033[0;36m'
NC = '\033[0m'  # No Color
TMPDIR = os.getenv("TMPDIR", "/tmp")

# Script directory for local hosts.json
SCRIPT_DIR = Path(__file__).parent
HOSTS_JSON_PATH = SCRIPT_DIR / "hosts.json"

# Predetermined hosts to skip for -P and -U actions (expand as needed)
SKIP_HOSTS = ["chroot", "manjaro"]

# Default SSH options
SSHOPT = []

VERBOSE = False
SERVER = ""
CLEAN = False

# Load hosts.json
try:
    with open(HOSTS_JSON_PATH) as f:
        hosts_data = json.load(f)
except FileNotFoundError:
    print(f"{RED}Error:{NC} {HOSTS_JSON_PATH} not found")
    sys.exit(1)

# Load config.json
try:
    with open(CONFIG_PATH) as f:
        config = json.load(f)
except FileNotFoundError:
    print(f"{RED}Error:{NC} {CONFIG_PATH} doesn't exist")
    sys.exit(1)

# Load rsync_mapping.json
try:
    with open(RSYNC_MAPPING_PATH) as f:
        rsync_mapping = json.load(f)
except FileNotFoundError:
    print(f"{RED}Error:{NC} {RSYNC_MAPPING_PATH} not found")
    sys.exit(1)

# Current hostname
HOSTNAME = os.getenv('HOSTNAME')

# --- Helpers ---
def run_cmd(cmd, cwd=None, check=True, capture_output=False):
    if VERBOSE:
        print(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=cwd, check=check, capture_output=capture_output, text=True)
    return result

def jsonq(key):
    keys = key.split('.')
    val = config
    for k in keys:
        val = val[k]
    return val

def jsonjson(key):
    keys = key.split('.')
    val = config
    for k in keys:
        val = val[k]
    return json.dumps(val)

def normalize_host(host):
    # Assuming normalization is to lowercase or as is; adjust if needed
    return host.lower()

def checknotroot():
    if os.geteuid() == 0:
        print(f"{RED}Error:{NC} Not running as root")
        sys.exit(1)

def is_skipped_host(host):
    for skip in SKIP_HOSTS:
        if host == skip or host.startswith(skip) or host.endswith(skip):
            return True
    return False

def gethostconn(host):
    if host not in hosts_data:
        raise ValueError(f"Host {host} not found")
    user = hosts_data[host].get('user')
    ip = hosts_data[host]['ip']
    if user:
        return f"{user}@{ip}"
    return ip

def gethostport(host):
    if host not in hosts_data:
        return 22
    return hosts_data[host].get('port', 22)

def gethostaddr(host):
    # Returns ip:port
    ip = hosts_data[host]['ip']
    port = gethostport(host)
    return f"{ip}:{port}"

def gethostip(host):
    conn = gethostconn(host)
    if '@' in conn:
        return conn.split('@', 1)[1]
    return conn

def gethosthome(host):
    return hosts_data[host].get('home', '/home/mike')

def copy_local_to_repo(host_key, verbose=False):
    home = os.path.expanduser("~")
    dotfiles_dir = os.path.join(home, DOTFILES_DIR)
    if host_key not in rsync_mapping:
        return
    for mapping in rsync_mapping[host_key]:
        src, dst = mapping.split(':', 1)
        src_path = os.path.join(home, dst)
        dst_path = os.path.join(dotfiles_dir, src)
        if os.path.exists(src_path):
            os.makedirs(os.path.dirname(dst_path), exist_ok=True)
            shutil.copy2(src_path, dst_path)
            if verbose:
                print(f"Copied {src_path} to {dst_path}")

def copy_repo_to_local(host_key, verbose=False):
    home = os.path.expanduser("~")
    dotfiles_dir = os.path.join(home, DOTFILES_DIR)
    if host_key not in rsync_mapping:
        return
    for mapping in rsync_mapping[host_key]:
        src, dst = mapping.split(':', 1)
        src_path = os.path.join(dotfiles_dir, src)
        dst_path = os.path.join(home, dst)
        if os.path.exists(src_path):
            os.makedirs(os.path.dirname(dst_path), exist_ok=True)
            shutil.copy2(src_path, dst_path)
            if verbose:
                print(f"Copied {src_path} to {dst_path}")

# --- Config & dotfiles ---
def getconfig():
    global DOTFILES_DIR, BACKUPDIR, REMOTEDSPATH, REMOTEBACKUPDIR
    dotfiles_dir = jsonq('dotfiles_dir')
    if dotfiles_dir:
        DOTFILES_DIR = dotfiles_dir
        norm_dir = normalize_host(DOTFILES_DIR)
        BACKUPDIR = os.path.join(os.path.expanduser("~"), ".backup", norm_dir)
        REMOTEDSPATH = f"{DOTFILES_DIR}/dotsync/bin"
        REMOTEBACKUPDIR = f"$HOME/.backup/{norm_dir}"

def checkdirs():
    if not os.path.isdir(os.path.join(os.path.expanduser("~"), DOTFILES_DIR)):
        print(f"{RED}Error:{NC} {os.path.join(os.path.expanduser('~'), DOTFILES_DIR)} doesn't exist, run dotsync -I")
        sys.exit(1)
    os.makedirs(BACKUPDIR, exist_ok=True)

def getfiles(host_key):
    global SRCFILES
    host_key = normalize_host(host_key)
    if host_key in rsync_mapping:
        SRCFILES = rsync_mapping[host_key]
    else:
        SRCFILES = []
        print(f"{YELLOW}Warning:{NC} No dotfiles found in {RSYNC_MAPPING_PATH}")

def getrealdotfile(input_str):
    global SRCFILE, DSTFILE, REALFILE, DOTFILE, DOTFILE_DIR
    SRCFILE = input_str.split(':')[0]
    DSTFILE = input_str.split(':', 1)[1] if ':' in input_str else ""
    if not DSTFILE:
        DSTFILE = os.path.basename(SRCFILE)
    DSTFILE = DSTFILE.replace('/d.', '/.').replace('d.', '.')
    if DSTFILE.endswith('.sh'):
        DSTFILE = DSTFILE[:-3]

    home = os.path.expanduser("~")
    dotfiles_dir = os.path.join(home, DOTFILES_DIR)
    host_variants = ["localhost", HOSTNAME, os.getenv('DOMAIN', '')]
    REALFILE = ""
    for v in host_variants:
        if not v:
            continue
        norm_v = normalize_host(v)
        candidate = os.path.join(dotfiles_dir, SRCFILE + '.d', norm_v)
        if os.path.exists(candidate):
            REALFILE = candidate
            break
    if not REALFILE:
        REALFILE = os.path.join(dotfiles_dir, SRCFILE)

    DOTFILE = os.path.join(home, DSTFILE)
    DOTFILE_DIR = os.path.dirname(DOTFILE)

def symlink():
    home = os.path.expanduser("~")
    dotfiles_dir = os.path.join(home, DOTFILES_DIR)
    backup_dir = BACKUPDIR
    symlink_record = SYMLINK_RECORD
    hostname = HOSTNAME

    # Clean existing symlinks
    if os.path.exists(symlink_record):
        with open(symlink_record) as f:
            for line in f:
                line = line.strip()
                if line.startswith('#') or not line:
                    continue
                if os.path.islink(line):
                    os.remove(line)
                    if VERBOSE:
                        print(f"{MAGENTA}Removed old symlink:{NC} {line}")

    # Create new symlinks
    with open(symlink_record, 'w') as f:
        for mapping in rsync_mapping.get(normalize_host(hostname), []):
            src, dst = mapping.split(':', 1)
            realfile = ""
            host_variants = ["localhost", hostname, os.getenv('DOMAIN', '')]
            for v in host_variants:
                if not v:
                    continue
                norm_v = normalize_host(v)
                candidate = os.path.join(dotfiles_dir, src + '.d', norm_v)
                if os.path.exists(candidate):
                    realfile = candidate
                    break
            if not realfile:
                realfile = os.path.join(dotfiles_dir, src)

            dotfile = os.path.join(home, dst)
            dotfile_dir = os.path.dirname(dotfile)

            if os.path.exists(dotfile) and not os.path.islink(dotfile):
                backup_path = os.path.join(backup_dir, os.path.relpath(dotfile, home))
                os.makedirs(os.path.dirname(backup_path), exist_ok=True)
                shutil.move(dotfile, backup_path)
                if VERBOSE:
                    print(f"Backed up {dotfile} to {backup_path}")

            os.makedirs(dotfile_dir, exist_ok=True)
            os.symlink(realfile, dotfile)
            f.write(f"{dotfile}\n")
            if VERBOSE:
                print(f"Symlinked {realfile} to {dotfile}")

# --- Git ---
def termux_trigger(host):
    conn = gethostconn(host)
    port = gethostport(host)
    addr = gethostip(host)
    trigger_out = os.path.join(TMPDIR, "trigger.out")
    cmd = [os.path.join(os.path.expanduser("~/.dotfiles/common/bin/send_command")), "termux-wake-lock && sshd && exit 0"]
    try:
        proc = subprocess.Popen(cmd, stdout=open(trigger_out, 'w'), stderr=subprocess.DEVNULL)
        time.sleep(1)
        proc.terminate()
        with open(trigger_out) as f:
            if "Trigger sent" in f.read():
                for _ in range(30):
                    time.sleep(1)
                    if subprocess.run(["ssh", "-p", str(port)] + SSHOPT + [conn, "date"], capture_output=True).returncode == 0:
                        return True
                return False
            else:
                return False
    except:
        return False
    finally:
        os.remove(trigger_out)

def is_termux_host(host):
    return host == TERMUX_HOSTNAME

def is_chroot_host(host):
    return "chroot" in host

def is_termux_related_host(host):
    return is_termux_host(host) or is_chroot_host(host)

def run_remote_action(host, action):
    conn = gethostconn(host)
    port = gethostport(host)
    addr = gethostip(host)
    remote_home = gethosthome(host)

    print(f"{CYAN}🔄 Rsyncing repo with {host}...{NC}")
    run_cmd(["rsync", "-azc", "-e", f"ssh -p {port}", f"{os.path.expanduser('~')}/{DOTFILES_DIR}/", f"{conn}:{remote_home}/{DOTFILES_DIR}/"])

    print(f"{CYAN}⚙️ Running dotsync -L --update on {host}...{NC}")
    run_cmd = f"cd {remote_home}/{DOTFILES_DIR} && dotsync -L --update {' '.join(DOTSYNCOPT)}"

    if is_chroot_host(host) or host == "manjaro":
        chroot_path = hosts_data[host].get('chroot_path', '/data/local/tmp/chrootubuntu/home/mike')
        run_cmd = f"su -c /data/local/tmp/start.sh -c 'cd {chroot_path}/{DOTFILES_DIR} && dotsync -L --update {' '.join(DOTSYNCOPT)}'"

    result = subprocess.run(["ssh", "-p", str(port)] + SSHOPT + [conn, run_cmd])
    if result.returncode != 0:
        if is_termux_related_host(host):
            print(f"{YELLOW}Host {host} appears down, attempting Termux trigger...{NC}")
            if termux_trigger(host):
                print(f"{GREEN}Host {host} woke up, retrying...{NC}")
                subprocess.run(["ssh", "-p", str(port)] + SSHOPT + [conn, run_cmd])
            else:
                print(f"{RED}Failed to wake Termux host {host}{NC}")
        else:
            print(f"{YELLOW}Host {host} unreachable, skipping.{NC}")

def shellremote(target):
    if target == "all":
        hosts = [h for h in hosts_data if h != HOSTNAME]
    else:
        hosts = [target]
    for h in hosts:
        conn = gethostconn(h)
        port = gethostport(h)
        addr = gethostip(h)

        if VERBOSE:
            print(f"{BLUE}Executing on {h} ({conn}){NC}")

        remote_cmd = f"cd \$HOME/{DOTFILES_DIR} && {REMOTE_COMMAND}"

        if is_chroot_host(h):
            remote_cmd = f"su -c /data/local/tmp/start.sh -c 'cd \$HOME/{DOTFILES_DIR} && {REMOTE_COMMAND}'"

        result = subprocess.run(["ssh", "-p", str(port)] + SSHOPT + [conn, remote_cmd])
        if result.returncode != 0:
            if is_termux_related_host(h):
                print(f"{YELLOW}Host {h} appears down, attempting Termux trigger...{NC}")
                if termux_trigger(h):
                    print(f"{GREEN}Termux host {h} woke up, retrying shell command...{NC}")
                    subprocess.run(["ssh", "-p", str(port)] + SSHOPT + [conn, remote_cmd])
                else:
                    print(f"{RED}Failed to wake Termux host {h}, skipping.{NC}")
            else:
                print(f"{YELLOW}Host {h} unreachable, skipping.{NC}")

def ssh_check_with_trigger(host):
    conn = gethostconn(host)
    port = gethostport(host)
    addr = gethostip(host)

    if subprocess.run(["ssh", "-p", str(port)] + SSHOPT + ["-o", "ConnectTimeout=2", conn, "date"], capture_output=True).returncode == 0:
        return True
    else:
        if is_termux_related_host(host):
            if termux_trigger(host):
                if subprocess.run(["ssh", "-p", str(port)] + SSHOPT + ["-o", "ConnectTimeout=2", conn, "date"], capture_output=True).returncode == 0:
                    return True
        return False

def gitremote(target, action):
    getgitorigin()
    if target == "all":
        hosts = gethosts("git")
    else:
        validhosttype("git", target)
        hosts = [target]
    for h in hosts:
        conn = gethostconn(h)
        port = gethostport(h)
        addr = gethostip(h)

        if ssh_check_with_trigger(h):
            if action == "pull":
                cmd = f"""
set -e
cd $HOME/{DOTFILES_DIR}
if ! git diff --quiet || ! git diff --cached --quiet; then
  echo -e "{YELLOW}⚠️ Local changes detected — stashing before sync{NC}"
  git stash push -m 'Auto-stash before sync'
fi
git fetch --quiet
local_head=$(git rev-parse HEAD)
remote_head=$(git rev-parse origin/main)
if [[ "$local_head" != "$remote_head" ]]; then
  echo -e "{BLUE}🔄 Remote changes detected — resetting local copy{NC}"
  git reset --hard origin/main --quiet
  echo -e "{GREEN}✅ Local copy updated{NC}"
else
  echo -e "{GREEN}ℹ️ Local copy already up to date{NC}"
fi
if git stash list | grep -q 'Auto-stash before sync'; then
  echo -e "{BLUE}📦 Reapplying stashed changes...{NC}"
  if ! git stash pop; then
    echo -e "{RED}❌ Conflict during stash pop — manual resolution required{NC}"
    exit 1
  fi
  echo -e "{GREEN}✅ Stash reapplied successfully{NC}"
fi
{REMOTEDSPATH}/dotsync -L {' '.join(DOTSYNCOPT)}
"""
                if is_chroot_host(h) or h == "manjaro":
                    chroot_path = hosts_data[h].get('chroot_path', '/data/local/tmp/chrootubuntu/home/mike')
                    cmd = f"su -c /data/local/tmp/start.sh -c \"{cmd}\""
                subprocess.run(["ssh", "-p", str(port)] + SSHOPT + [conn, f"bash -c '{cmd}'"])
            elif action == "init":
                init_cmd = f"""
set -e
[[ -e {DOTFILES_DIR} ]] && mkdir -p {REMOTEBACKUPDIR} && mv {DOTFILES_DIR} {REMOTEBACKUPDIR}.old
[[ -L $HOME/.ssh ]] && rm -f $HOME/.ssh
git clone --recursive {ORIGIN} $HOME/{DOTFILES_DIR}
{REMOTEDSPATH}/dotsync -d {DOTFILES_DIR} -I {' '.join(DOTSYNCOPT)}
{REMOTEDSPATH}/dotsync -d {DOTFILES_DIR} -L {' '.join(DOTSYNCOPT)}
"""
                if is_chroot_host(h) or h == "manjaro":
                    chroot_path = hosts_data[h].get('chroot_path', '/data/local/tmp/chrootubuntu/home/mike')
                    init_cmd = f"su -c /data/local/tmp/start.sh -c \"{init_cmd}\""
                subprocess.run(["ssh", "-p", str(port)] + SSHOPT + ["-t", conn, f"bash -c '{init_cmd}'"])
        else:
            print(f"{YELLOW}Warning:{NC} Host {BLUE}{h}{NC} is down, skipping git operations.")

def getgitorigin():
    global ORIGIN
    dotfiles_dir = os.path.join(os.path.expanduser("~"), DOTFILES_DIR)
    if os.path.isdir(dotfiles_dir):
        try:
            result = run_cmd(["git", "config", "--get", "remote.origin.url"], cwd=dotfiles_dir, capture_output=True)
            ORIGIN = result.stdout.strip()
        except:
            ORIGIN = ""
    else:
        ORIGIN = ""

def gitpull(sub):
    getgitorigin()
    dotfiles_dir = os.path.join(os.path.expanduser("~"), DOTFILES_DIR)

    # Commit local changes before pulling
    if not run_cmd(["git", "diff", "--quiet"], cwd=dotfiles_dir, check=False).returncode == 0 or not run_cmd(["git", "diff", "--cached", "--quiet"], cwd=dotfiles_dir, check=False).returncode == 0:
        print(f"{YELLOW}⚠️ Local changes detected — committing before pull{NC}")
        gitcommit("Auto-commit before git pull")

    if run_cmd(["git", "pull", "--rebase"] + GITOPT, cwd=dotfiles_dir, check=False).returncode != 0:
        print(f"{RED}Error:{NC} Git pull failed.")
        return 1

    if sub == "all":
        run_cmd(["git", "submodule", "sync"] + GITSUBOPT, cwd=dotfiles_dir)
        run_cmd(["git", "submodule", "foreach", "--recursive", "git", "fetch"] + GITSUBOPT, cwd=dotfiles_dir)
        run_cmd(["git", "submodule", "update", "--init", "--recursive"] + GITSUBOPT, cwd=dotfiles_dir)

    # Copy files from repo folder back to local paths after pulling
    copy_repo_to_local(HOSTNAME)

    print(f"{GREEN}✅ Git pull completed{NC}")

def gitcommit(msg="Update dotfiles"):
    dotfiles_dir = os.path.join(os.path.expanduser("~"), DOTFILES_DIR)
    run_cmd(["git", "add", "-A"], cwd=dotfiles_dir)
    if run_cmd(["git", "diff", "--cached", "--quiet"], cwd=dotfiles_dir, check=False).returncode == 0:
        print(f"{YELLOW}ℹ️ No changes to commit{NC}")
        return 0
    run_cmd(["git", "commit", "-m", msg] + GITOPT, cwd=dotfiles_dir)
    print(f"{GREEN}✅ Committed: '{msg}'{NC}")

def gitpush():
    dotfiles_dir = os.path.join(os.path.expanduser("~"), DOTFILES_DIR)
    if run_cmd(["git", "push"] + GITOPT, cwd=dotfiles_dir, check=False).returncode == 0:
        print(f"{GREEN}✅ Pushed to remote{NC}")
    else:
        print(f"{RED}❌ Push failed — pull first{NC}")
        return 1

def initlocal():
    dotfiles_dir = os.path.join(os.path.expanduser("~"), DOTFILES_DIR)
    run_cmd(["git", "submodule", "update", "--init", "--recursive"] + GITSUBOPT, cwd=dotfiles_dir)

def validhosttype(hosttype, host):
    if not host:
        print("*** Host not specified ***")
        sys.exit(1)
    hk = normalize_host(host)
    if hk not in hosts_data:
        print(f"*** {host} not found for {hosttype} ***")
        sys.exit(1)
    # Assuming hosts_data has a 'git' field or similar; adjust as needed
    if hosttype == "git" and not hosts_data[hk].get('git', True):  # Placeholder
        print(f"*** {host} not found for {hosttype} ***")
        sys.exit(1)

def validhost(host):
    if not host:
        print("*** Host not specified ***")
        sys.exit(1)
    hk = normalize_host(host)
    if hk not in hosts_data:
        print(f"*** {host} not in config ***")
        sys.exit(1)

def gethosts(hosttype):
    hk = normalize_host(HOSTNAME)
    hosts = [h for h in hosts_data if h != HOSTNAME and hosts_data[h].get('git', True)]  # Placeholder for type
    if VERBOSE:
        print(f"{CYAN}*** Hosts for {hosttype}: ***{NC}\n{hosts}")
    return hosts

def allhosts():
    gitremote("all", "pull")

def run_build():
    script_dir = Path(__file__).parent
    build_script = script_dir / "build.py"
    if not build_script.exists():
        print(f"{RED}Error:{NC} build.py not found in {script_dir}")
        sys.exit(1)
    run_cmd(["python3", str(build_script)] + BUILD_FLAGS)

def checkupdate():
    getgitorigin()
    dotfiles_dir = os.path.join(os.path.expanduser("~"), DOTFILES_DIR)
    run_cmd(["git", "fetch", "--quiet"], cwd=dotfiles_dir)

    # Determine remote branch name
    try:
        result = run_cmd(["git", "symbolic-ref", "refs/remotes/origin/HEAD"], cwd=dotfiles_dir, capture_output=True)
        remote_branch = result.stdout.strip().split('/')[-1]
    except:
        remote_branch = "origin/main"

    local_head = run_cmd(["git", "rev-parse", "HEAD"], cwd=dotfiles_dir, capture_output=True).stdout.strip()
    remote_head = run_cmd(["git", "rev-parse", remote_branch], cwd=dotfiles_dir, capture_output=True).stdout.strip()

    if local_head == remote_head:
        print(f"{GREEN}✅ Local repository is up to date with remote.{NC}")
        sys.exit(0)
    elif run_cmd(["git", "merge-base", "--is-ancestor", local_head, remote_head], cwd=dotfiles_dir, check=False).returncode == 0:
        print(f"{RED}Error:{NC} Local repository is behind remote.")
        sys.exit(1)
    elif run_cmd(["git", "merge-base", "--is-ancestor", remote_head, local_head], cwd=dotfiles_dir, check=False).returncode == 0:
        print(f"{YELLOW}Warning:{NC} Local repository is ahead of remote.")
        sys.exit(0)
    else:
        print(f"{RED}Error:{NC} Local and remote repositories have diverged.")
        sys.exit(1)

def push():
    getgitorigin()
    dotfiles_dir = os.path.join(os.path.expanduser("~"), DOTFILES_DIR)
    run_cmd(["git", "fetch", "--quiet"], cwd=dotfiles_dir)

    try:
        result = run_cmd(["git", "symbolic-ref", "refs/remotes/origin/HEAD"], cwd=dotfiles_dir, capture_output=True)
        remote_branch = result.stdout.strip().split('/')[-1]
    except:
        remote_branch = "origin/main"

    local_head = run_cmd(["git", "rev-parse", "HEAD"], cwd=dotfiles_dir, capture_output=True).stdout.strip()
    remote_head = run_cmd(["git", "rev-parse", remote_branch], cwd=dotfiles_dir, capture_output=True).stdout.strip()

    if local_head == remote_head:
        print(f"{GREEN}✅ Local repository is up to date with remote.{NC}")
    elif run_cmd(["git", "merge-base", "--is-ancestor", local_head, remote_head], cwd=dotfiles_dir, check=False).returncode == 0:
        print(f"{YELLOW}⚠️ Local repository is behind remote, pulling first...{NC}")

        # Check for unstaged or staged changes
        if not run_cmd(["git", "diff", "--quiet"], cwd=dotfiles_dir, check=False).returncode == 0 or not run_cmd(["git", "diff", "--cached", "--quiet"], cwd=dotfiles_dir, check=False).returncode == 0:
            print(f"{YELLOW}⚠️ Local changes detected — committing before pull{NC}")
            gitcommit("Auto-commit before git pull")

        # Abort any ongoing rebase
        run_cmd(["git", "rebase", "--abort"], cwd=dotfiles_dir, check=False)

        if run_cmd(["git", "pull", "--rebase"] + GITOPT, cwd=dotfiles_dir, check=False).returncode != 0:
            print(f"{YELLOW}⚠️ Pull with rebase failed, trying stash and pull...{NC}")
            run_cmd(["git", "stash", "push", "-m", "Auto-stash before pull"], cwd=dotfiles_dir)
            if run_cmd(["git", "pull", "--rebase"] + GITOPT, cwd=dotfiles_dir, check=False).returncode != 0:
                print(f"{RED}Error:{NC} Git pull failed even after stashing, aborting push.")
                run_cmd(["git", "stash", "pop"], cwd=dotfiles_dir, check=False)
                sys.exit(1)
            print(f"{GREEN}✅ Pull succeeded after stashing{NC}")
            run_cmd(["git", "stash", "pop"], cwd=dotfiles_dir, check=False)
    else:
        print(f"{YELLOW}⚠️ Local repository is ahead of remote or diverged.{NC}")
    copy_local_to_repo(HOSTNAME)
    gitcommit()
    gitpush()

def options():
    parser = argparse.ArgumentParser(description="dotsync v2.1.1 - Sync dotfiles safely")
    parser.add_argument('-H', '--host', help='Target host (or ALL)')
    parser.add_argument('-K', action='store_true', help='Automatically accept unknown hosts in known_hosts')
    parser.add_argument('-v', '--verbose', action='store_true', help='Verbose output')
    parser.add_argument('-V', '--version', action='store_true', help='Show version')
    parser.add_argument('-I', '--init', action='store_true', help='Initialise a machine using dotsync')
    parser.add_argument('-L', '--link', nargs='?', const='', help='Symlink available dotfiles into $HOME')
    parser.add_argument('-U', '--update-all', action='store_true', help='Update to latest dotfiles including submodules (git only)')
    parser.add_argument('-u', '--update', action='store_true', help='Update to latest dotfiles (git only)')
    parser.add_argument('-p', '--push', action='store_true', help='Push any local changes to the repo (git only)')
    parser.add_argument('-P', '--push-all', action='store_true', help='Push any local changes to the repo (git only)')
    parser.add_argument('-A', '--all', action='store_true', help='Update dotfiles and submodules on all known hosts')
    parser.add_argument('-a', '--all-hosts', action='store_true', help='Update dotfiles on all known hosts')
    parser.add_argument('-l', '--list', action='store_true', help='List configured hosts and dotfiles')
    parser.add_argument('-d', '--dotfiles-dir', help='Dotfiles directory (default: ~/.dotfiles)')
    parser.add_argument('-f', '--config', help='Config file (default: ~/.dotfiles/.dotsyncrc.json)')
    parser.add_argument('-X', '--checkupdate', action='store_true', help='Check if local repo is up to date')
    parser.add_argument('-c', '--shell', help='Run arbitrary shell command on all known machines')
    parser.add_argument('-g', '--shell-git', help='Run shell command on git-configured hosts')
    parser.add_argument('-B', '--build', nargs='?', const='', help='Run build script')

    args = parser.parse_args()

    global VERBOSE, SERVER, SSHOPT, ACTION, BUILD_FLAGS, UPDATEOPT, ALLOPT, REMOTE_COMMAND, DOTFILES_DIR, CONFIG_PATH

    if args.verbose:
        VERBOSE = True
        GITOPT = ["-v"]
        GITSUBOPT = []
        DOTSYNCOPT = ["-v"]

    if args.version:
        print(f"dotsync {DOTSYNC_VERSION}")
        sys.exit(0)

    if args.host:
        SERVER = args.host

    if args.K:
        SSHOPT = ["-o", "StrictHostKeyChecking=no"]

    if args.init:
        ACTION = "init"
    elif args.link is not None:
        ACTION = "link"
        BUILD_FLAGS = args.link.split() if args.link else []
    elif args.update_all:
        ACTION = "pull"
        UPDATEOPT = "all"
    elif args.update:
        ACTION = "pull"
    elif args.push or args.push_all:
        ACTION = "push"
    elif args.all or args.all_hosts:
        ACTION = "all"
        ALLOPT = "all"
    elif args.list:
        ACTION = "list"
    elif args.checkupdate:
        ACTION = "checkupdate"
    elif args.shell:
        ACTION = "shell"
        REMOTE_COMMAND = args.shell
    elif args.shell_git:
        ACTION = "shell"
        REMOTE_COMMAND = args.shell_git
    elif args.build is not None:
        ACTION = "build"
        BUILD_FLAGS = args.build.split() if args.build else []
    else:
        parser.print_help()
        sys.exit(1)

    if args.dotfiles_dir:
        DOTFILES_DIR = args.dotfiles_dir
    if args.config:
        CONFIG_PATH = args.config

def doaction():
    if ACTION == "init":
        if not SERVER:
            initlocal()
        else:
            gitremote(SERVER, "init")
        sys.exit(0)
    elif ACTION == "list":
        validhost(HOSTNAME)
        listconfig()
        sys.exit(0)
    elif ACTION == "link":
        validhost(HOSTNAME)
        run_build()
        if run_cmd(["python3", str(Path(__file__).parent / "build.py")] + BUILD_FLAGS, check=False).returncode != 0:
            print(f"{RED}*** build.py failed, aborting link ***{NC}")
            sys.exit(1)
        symlink()
        sys.exit(0)
    elif ACTION == "shell":
        if not SERVER:
            SERVER = "all"
        shellremote(SERVER)
        sys.exit(0)
    elif ACTION == "pull":
        hosts = gethosts("git")
        localhost = HOSTNAME

        if UPDATEOPT == "all":
            # -U: others push, then local pulls
            for h in hosts:
                if is_skipped_host(h):
                    print(f"{YELLOW}Skipping predetermined host: {h}{NC}")
                    continue
                if "chroot" in h:
                    print(f"{YELLOW}Skipping non-remote host: {h}{NC}")
                    continue
                if h != localhost:
                    print(f"Pushing remote host: {h}")
                    run_remote_action(h, "push")
            print(f"Updating local host: {localhost}")
            gitpull(UPDATEOPT)
        else:
            # Original pull behavior (-u)
            for h in hosts:
                if is_skipped_host(h):
                    print(f"{YELLOW}Skipping predetermined host: {h}{NC}")
                    continue
                if "chroot" in h:
                    print(f"{YELLOW}Skipping non-remote host: {h}{NC}")
                    continue
                if h == localhost:
                    print(f"Updating local host: {h}")
                    gitpull(UPDATEOPT)
                else:
                    print(f"Updating remote host: {h}")
                    run_remote_action(h, "pull")
        sys.exit(0)
    elif ACTION == "push":
        # -p/-P: local push, then others pull
        hosts = gethosts("git")
        localhost = HOSTNAME

        print(f"Pushing local host: {localhost}")
        push()
        # Skip remotes if this is local-only (-p), or apply skips for full (-P)
        if not args.push_all:  # Assuming -P is full; adjust if needed via flag
            for h in hosts:
                if is_skipped_host(h):
                    print(f"{YELLOW}Skipping predetermined host: {h}{NC}")
                    continue
                if "chroot" in h:
                    print(f"{YELLOW}Skipping non-remote host: {h}{NC}")
                    continue
                if h != localhost:
                    print(f"Updating remote host: {h}")
                    run_remote_action(h, "pull")
        sys.exit(0)
    elif ACTION == "all":
        allhosts()
        sys.exit(0)
    elif ACTION == "build":
        run_build()
        sys.exit(0)
    elif ACTION == "checkupdate":
        checkupdate()
    else:
        print(f"{RED}Error:{NC} Unknown action: {ACTION}")
        usage()
        sys.exit(1)

def usage():
    print(f"{CYAN}dotsync {DOTSYNC_VERSION} - Sync your dotfiles safely{NC}\n")

    print(f"{GREEN}Actions:{NC}")
    print(f"  {YELLOW}-l{NC}          List configured hosts and dotfiles")
    print(f"  {YELLOW}-I{NC}          Initialise a machine using dotsync")
    print(f"  {YELLOW}-L{NC}          Symlink available dotfiles into \$HOME")
    print(f"  {YELLOW}-C{NC}          Clean broken symlinks")
    print(f"  {YELLOW}-u{NC}          Update to latest dotfiles (git only)")
    print(f"  {YELLOW}-U{NC}          Update to latest dotfiles including submodules (git only)")
    print(f"  {YELLOW}-P{NC}          Push any local changes to the repo (git only)")
    print(f"  {YELLOW}-c CMD{NC}      Run arbitrary shell command on all known machines")
    print(f"  {YELLOW}-g CMD{NC}      Run shell command on git-configured hosts\n")

    print(f"{GREEN}Remote hosts:{NC}")
    print(f"  {YELLOW}-H HOST{NC}     Target host (or ALL)")
    print(f"  {YELLOW}-K{NC}          Automatically accept unknown hosts in known_hosts\n")

    print(f"{GREEN}Update everything:{NC}")
    print(f"  {YELLOW}-a{NC}          Update dotfiles on all known hosts")
    print(f"  {YELLOW}-A{NC}          Update dotfiles and submodules on all known hosts\n")

    print(f"{GREEN}Extras:{NC}")
    print(f"  {YELLOW}-d DIR{NC}      Dotfiles directory (default: ~/.dotfiles)")
    print(f"  {YELLOW}-f FILE{NC}     Config file (default: ~/.dotfiles/.dotsyncrc.json)")
    print(f"  {YELLOW}-v{NC}          Verbose output")
    print(f"  {YELLOW}-V{NC}          Show version")
    print(f"  {YELLOW}-h{NC}          Show this help message\n")

    print(f"{RED}WARNING:{NC} Using -I, -U, -A can overwrite files on remote hosts. Use with care.")

def listconfig():
    print(f"{CYAN}dotsync {DOTSYNC_VERSION} configuration:{NC}\n")

    getgitorigin()
    if ORIGIN:
        print(f"{GREEN}Origin Git server:{NC} {ORIGIN}\n")

    print(f"{GREEN}Configured git hosts:{NC}")
    hosts = gethosts("git")
    if hosts:
        for h in hosts:
            if h == HOSTNAME:
                print(f"  {YELLOW}{h}{NC} {CYAN}(current){NC}")
            else:
                print(f"  {YELLOW}{h}{NC}")
        print(f"  {YELLOW}{HOSTNAME}{NC} {CYAN}(current){NC}")
        print()
    else:
        print("  None\n")

    print(f"{GREEN}Configured dotfiles (from rsync mapping):{NC}")
    mappings = rsync_mapping.get(normalize_host(HOSTNAME), [])
    for mapping in mappings:
        src, dst = mapping.split(':', 1)
        src_path = f"$DOTFILES/{src}"
        if not dst or dst == "null":
            dst_path = f"{RED}(none){NC}"
        else:
            dst_path = f"$HOME/{dst}"
        print(f"  {YELLOW}{src_path}{NC} -> {CYAN}{dst_path}{NC}")
    print()

    getfiles(HOSTNAME)
    if SRCFILES:
        print(f"{GREEN}Configured dotfiles (from config):{NC}")
        for file in SRCFILES:
            getrealdotfile(file)
            src, dst = file.split(':', 1) if ':' in file else (file, "")
            if not dst or dst in ["None", "null"]:
                dst_path = f"{RED}(none){NC}"
            else:
                dst_path = f"$HOME/{dst}"
            src_path = f"$DOTFILES/{src}"
            print(f"  {YELLOW}{src_path}{NC} -> {CYAN}{dst_path}{NC}")
        print()

# --- Entry point ---
if __name__ == "__main__":
    checknotroot()
    options()
    getconfig()
    checkdirs()
    doaction()
