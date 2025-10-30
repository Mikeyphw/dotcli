#!/usr/bin/env python3
# dotsync v2.1.1 - Sync dotfiles using Git + JSON config (enhanced) - Python conversion

import os
import sys
import subprocess
import json
import argparse
import tempfile
import time
import socket
from pathlib import Path
from rich.console import Console
from rich.text import Text

# Initialize Rich console
console = Console()

# Version
DOTSYNC_VERSION = "2.1.1"

# Defaults
DOTFILES_DIR = os.environ.get("DOTFILES_DIR", ".dotfiles")
CONFIG = os.path.expanduser("~/.dotfiles/bin/dotsyncrc.json")
BACKUPDIR = os.path.expanduser("~/.backup/" + DOTFILES_DIR.lstrip("."))
GITOPT = ["-q"]
GITSUBOPT = ["--quiet"]
DOTSYNCOPT = []
UPDATEOPT = []
ALLOPT = []
REMOTEDSPATH = f"$HOME/{DOTFILES_DIR}/bin"
REMOTEBACKUPDIR = f"$HOME/.backup/{DOTFILES_DIR.lstrip('.')}"
SYMLINK_RECORD = os.path.expanduser("~/.dotsync_symlinks")
TERMUX_HOSTNAME = "termux"
RSYNC_MAPPING = os.path.expanduser("~/.dotfiles/bin/rsync_files.json")
TMPDIR = os.environ.get("TMPDIR", "/tmp")

# Script directory for local hosts.json
SCRIPT_DIR = Path(__file__).parent
HOSTS_JSON = SCRIPT_DIR / "hosts.json"

# Predetermined hosts to skip for -P and -U actions (expand as needed)
SKIP_HOSTS = ["chroot", "manjaro"]

# Default SSH options
SSHOPT = []

# Globals
VERBOSE = False
SERVER = ""
CLEAN = False
ACTION = ""
HOSTNAME = os.environ.get("HOSTNAME", socket.gethostname())
DSHOST = HOSTNAME  # Use HOSTNAME as per instruction

# Trap SIGINT equivalent
import signal
signal.signal(signal.SIGINT, lambda sig, frame: sys.exit(0))

# Helpers
def jsonq(key, config_file=CONFIG):
    with open(config_file, 'r') as f:
        data = json.load(f)
    keys = key.split('.')
    for k in keys:
        data = data.get(k, {})
    return data

def jsonjson(key, config_file=CONFIG):
    with open(config_file, 'r') as f:
        data = json.load(f)
    keys = key.split('.')
    for k in keys:
        data = data.get(k, {})
    return data

def normalize_host(host):
    # Assuming normalize_host is simple, perhaps lowercase or something; implement as needed
    return host.lower().replace(' ', '_')

def checknotroot():
    if os.geteuid() == 0:
        console.print("[red]Error:[/red] Not running as root")
        sys.exit(1)

def is_skipped_host(host):
    for skip in SKIP_HOSTS:
        if host == skip or host.startswith(skip) or host.endswith(skip):
            return True
    return False

# Host connection details
def gethostconn(host):
    user = get_host_field(host, "user")
    ip = get_host_field(host, "ip")
    if user and user != "null" and user != "":
        return f"{user}@{ip}"
    return ip

def gethostport(host):
    port = get_host_field(host, "port")
    return port or "22"

def gethostaddr(host):
    ip = get_host_field(host, "ip")
    port = gethostport(host)
    return f"{ip}:{port}"

def gethostip(host):
    conn = gethostconn(host)
    if '@' in conn:
        return conn.split('@', 1)[1]
    return conn

def get_host_field(host, field):
    with open(HOSTS_JSON, 'r') as f:
        data = json.load(f)
    host_key = normalize_host(host)
    return data.get("hosts", {}).get(host_key, {}).get(field)

# Copy functions (assuming json_helper.py has these; implement or call)
def copy_local_to_repo(rsync_mapping, host_key, home, repo, verbose=False):
    # Implement rsync logic or call subprocess
    # For now, placeholder
    pass

def copy_repo_to_local(rsync_mapping, host_key, repo, home, verbose=False):
    # Implement rsync logic or call subprocess
    pass

# Config & dotfiles
def getconfig():
    if not os.path.exists(CONFIG):
        console.print(f"[red]Error:[/red] {CONFIG} doesn't exist")
        sys.exit(1)
    dir_val = jsonq("dotfiles_dir")
    if dir_val:
        global DOTFILES_DIR, BACKUPDIR, REMOTEDSPATH, REMOTEBACKUPDIR
        DOTFILES_DIR = dir_val
        norm_dir = normalize_host(DOTFILES_DIR)
        BACKUPDIR = os.path.expanduser(f"~/.backup/{norm_dir}")
        REMOTEDSPATH = f"{DOTFILES_DIR}/dotsync/bin"
        REMOTEBACKUPDIR = f"$HOME/.backup/{norm_dir}"

def checkdirs():
    if not os.path.exists(os.path.expanduser(f"~/{DOTFILES_DIR}")) and ACTION != "init":
        console.print(f"[red]Error:[/red] ~/{DOTFILES_DIR} doesn't exist, run dotsync -I")
        sys.exit(1)
    os.makedirs(BACKUPDIR, exist_ok=True)

def getfiles():
    chk = DSHOST
    host_key = normalize_host(chk)
    # Assuming get_files_lines is implemented; for now, placeholder
    srcfiles = []  # Implement based on json_helper
    if not srcfiles:
        console.print("[yellow]Warning:[/yellow] No dotfiles found in hosts.json")
        sys.exit(1)
    return srcfiles

def getrealdotfile(input_str):
    srcfile = input_str.split(':')[0]
    dstfile = input_str.split(':', 1)[1] if ':' in input_str else ""
    if srcfile == dstfile:
        dstfile = os.path.basename(srcfile)
    dstfile = dstfile.replace('/d.', '/.').replace('d.', '.')
    if dstfile.startswith('.'):
        pass
    home = os.path.expanduser("~")
    realfile = ""
    host_variants = ["localhost", HOSTNAME, DSHOST, os.environ.get("DOMAIN", "")]
    for v in host_variants:
        if not v:
            continue
        norm_v = normalize_host(v)
        candidate = os.path.join(home, DOTFILES_DIR, srcfile + ".d", norm_v)
        if os.path.exists(candidate):
            realfile = candidate
            break
    if not realfile:
        realfile = os.path.join(home, DOTFILES_DIR, srcfile)
    if realfile.startswith(home) and dstfile.endswith('.sh'):
        dstfile = dstfile[:-3]
    dotfile = os.path.join(home, dstfile)
    dotfile_dir = os.path.dirname(dotfile)
    return realfile, dotfile, dotfile_dir

def symlink():
    # Clean existing symlinks
    if os.path.exists(SYMLINK_RECORD):
        with open(SYMLINK_RECORD, 'r') as f:
            for link in f:
                link = link.strip()
                if link.startswith('#') or not link:
                    continue
                if os.path.islink(link):
                    os.remove(link)
                    if VERBOSE:
                        console.print(f"[magenta]Removed old symlink:[/magenta] {link}")
    # Create new symlinks (implement based on json_helper)
    # Placeholder
    pass

# Git
def termux_trigger(host):
    conn = gethostconn(host)
    port = gethostport(host)
    addr = gethostip(host)
    trigger_out = os.path.join(TMPDIR, "trigger.out")
    try:
        with open(trigger_out, 'w') as f:
            subprocess.run(["timeout", "3s", os.path.expanduser("~/.dotfiles/common/bin/send_command"), "termux-wake-lock && sshd && exit 0"], stdout=f, timeout=3)
    except subprocess.TimeoutExpired:
        pass
    time.sleep(1)
    with open(trigger_out, 'r') as f:
        if "Trigger sent" in f.read():
            for _ in range(30):
                time.sleep(1)
                if subprocess.run(["ssh", "-p", port] + SSHOPT + [conn, "date"], capture_output=True).returncode == 0:
                    return True
            return False
        else:
            return False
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
    remote_home = get_host_field(host, "home") or "/home/mike"
    termux_host = is_termux_host(host)
    chroot_host = is_chroot_host(host) or host == "manjaro"
    console.print(f"[cyan]🔄 Rsyncing repo with {host}...[/cyan]")
    subprocess.run(["rsync", "-azc", "-e", f"ssh -p {port}", f"{os.path.expanduser('~')}/{DOTFILES_DIR}/", f"{conn}:{remote_home}/{DOTFILES_DIR}/"])
    console.print(f"[cyan]⚙️ Running dotsync -L --update on {host}...[/cyan]")
    run_cmd = f"cd {remote_home}/{DOTFILES_DIR} && dotsync -L --update {' '.join(DOTSYNCOPT)}"
    if chroot_host:
        chroot_path = get_host_field(host, "chroot_path") or "/data/local/tmp/chrootubuntu/home/mike"
        run_cmd = f"su -c /data/local/tmp/start.sh -c 'cd {chroot_path}/{DOTFILES_DIR} && dotsync -L --update {' '.join(DOTSYNCOPT)}'"
    result = subprocess.run(["ssh", "-p", port] + SSHOPT + [conn, run_cmd])
    if result.returncode != 0:
        if is_termux_related_host(host):
            console.print(f"[yellow]Host {host} appears down, attempting Termux trigger...[/yellow]")
            if termux_trigger(host):
                console.print(f"[green]Host {host} woke up, retrying...[/green]")
                subprocess.run(["ssh", "-p", port] + SSHOPT + [conn, run_cmd])
            else:
                console.print(f"[red]Failed to wake Termux host {host}[/red]")
        else:
            console.print(f"[yellow]Host {host} unreachable, skipping.[/yellow]")

def shellremote(target):
    if target == "all":
        # gethosts git equivalent
        hosts = []  # Implement
    else:
        validhosttype("ANY", target)
        hosts = [target]
    for h in hosts:
        conn = gethostconn(h)
        port = gethostport(h)
        addr = gethostip(h)
        if VERBOSE:
            console.print(f"[blue]Executing on {h} ({conn})[/blue]")
        termux_host = is_termux_host(h)
        chroot_host = is_chroot_host(h)
        remote_cmd = f"cd $HOME/{DOTFILES_DIR} && {REMOTE_COMMAND}"
        if chroot_host:
            remote_cmd = f"su -c /data/local/tmp/start.sh -c 'cd $HOME/{DOTFILES_DIR} && {REMOTE_COMMAND}'"
        result = subprocess.run(["ssh", "-p", port] + SSHOPT + [conn, remote_cmd])
        if result.returncode != 0:
            if is_termux_related_host(h):
                console.print(f"[yellow]Host {h} appears down, attempting Termux trigger...[/yellow]")
                if termux_trigger(h):
                    console.print(f"[green]Termux host {h} woke up, retrying shell command...[/green]")
                    subprocess.run(["ssh", "-p", port] + SSHOPT + [conn, remote_cmd])
                else:
                    console.print(f"[red]Failed to wake Termux host {h}, skipping.[/red]")
            else:
                console.print(f"[yellow]Host {h} unreachable, skipping.[/yellow]")

def ssh_check_with_trigger(host):
    conn = gethostconn(host)
    port = gethostport(host)
    addr = gethostip(host)
    result = subprocess.run(["ssh", "-p", port] + SSHOPT + ["-o", "ConnectTimeout=2", conn, "date"], capture_output=True)
    if result.returncode == 0:
        return True
    else:
        if is_termux_related_host(host):
            if termux_trigger(host):
                result = subprocess.run(["ssh", "-p", port] + SSHOPT + ["-o", "ConnectTimeout=2", conn, "date"], capture_output=True)
                if result.returncode == 0:
                    return True
        return False

def gitremote(target, action):
    getgitorigin()
    if target == "all":
        # gethosts git
        hosts = []  # Implement
    else:
        validhosttype("git", target)
        hosts = [target]
    for h in hosts:
        conn = gethostconn(h)
        port = gethostport(h)
        addr = gethostip(h)
        termux_host = is_termux_host(h)
        chroot_host = is_chroot_host(h)
        if ssh_check_with_trigger(h):
            if action == "pull":
                cmd = f"""
set -e
cd $HOME/{DOTFILES_DIR}
if ! git diff --quiet || ! git diff --cached --quiet; then
  echo -e "\\033[0;33m⚠️ Local changes detected — stashing before sync\\033[0m"
  git stash push -m 'Auto-stash before sync'
fi
git fetch --quiet
local_head=$(git rev-parse HEAD)
remote_head=$(git rev-parse origin/main)
if [[ "$local_head" != "$remote_head" ]]; then
  echo -e "\\033[0;34m🔄 Remote changes detected — resetting local copy\\033[0m"
  git reset --hard origin/main --quiet
  echo -e "\\033[0;32m✅ Local copy updated\\033[0m"
else
  echo -e "\\033[0;32mℹ️ Local copy already up to date\\033[0m"
fi
if git stash list | grep -q 'Auto-stash before sync'; then
  echo -e "\\033[0;34m📦 Reapplying stashed changes...\\033[0m"
  if ! git stash pop; then
    echo -e "\\033[0;31m❌ Conflict during stash pop — manual resolution required\\033[0m"
    exit 1
  fi
  echo -e "\\033[0;32m✅ Stash reapplied successfully\\033[0m"
fi
{REMOTEDSPATH}/dotsync -L {' '.join(DOTSYNCOPT)}
"""
                if chroot_host:
                    chroot_path = get_host_field(h, "chroot_path") or "/data/local/tmp/chrootubuntu/home/mike"
                    subprocess.run(["ssh", "-p", port] + SSHOPT + [conn, f"su -c /data/local/tmp/start.sh -c '{cmd}'"])
                else:
                    subprocess.run(["ssh", "-p", port] + SSHOPT + [conn, f"bash -c '{cmd}'"])
            elif action == "init":
                init_cmd = f"""
set -e
[[ -e {DOTFILES_DIR} ]] && mkdir -p {REMOTEBACKUPDIR} && mv {DOTFILES_DIR} {REMOTEBACKUPDIR}.old
[[ -L $HOME/.ssh ]] && rm -f $HOME/.ssh
git clone --recursive {ORIGIN} $HOME/{DOTFILES_DIR}
{REMOTEDSPATH}/dotsync -d {DOTFILES_DIR} -I {' '.join(DOTSYNCOPT)}
{REMOTEDSPATH}/dotsync -d {DOTFILES_DIR} -L {' '.join(DOTSYNCOPT)}
"""
                if chroot_host:
                    chroot_path = get_host_field(h, "chroot_path") or "/data/local/tmp/chrootubuntu/home/mike"
                    subprocess.run(["ssh", "-p", port] + SSHOPT + ["-t", conn, f"su -c /data/local/tmp/start.sh -c '{init_cmd}'"])
                else:
                    subprocess.run(["ssh", "-p", port] + SSHOPT + ["-t", conn, f"bash -c '{init_cmd}'"])
        else:
            console.print(f"[yellow]Warning:[/yellow] Host [blue]{h}[/blue] is down, skipping git operations.")

def getgitorigin():
    global ORIGIN
    result = subprocess.run(["git", "-C", os.path.expanduser(f"~/{DOTFILES_DIR}"), "config", "--get", "remote.origin.url"], capture_output=True, text=True)
    ORIGIN = result.stdout.strip() if result.returncode == 0 else ""

def gitpull(sub):
    getgitorigin()
    repo_path = os.path.expanduser(f"~/{DOTFILES_DIR}")
    # Commit local changes
    if not subprocess.run(["git", "-C", repo_path, "diff", "--quiet"], capture_output=True).returncode == 0 or not subprocess.run(["git", "-C", repo_path, "diff", "--cached", "--quiet"], capture_output=True).returncode == 0:
        console.print("[yellow]⚠️ Local changes detected — committing before pull[/yellow]")
        gitcommit("Auto-commit before git pull")
    if subprocess.run(["git", "-C", repo_path, "pull", "--rebase"] + GITOPT).returncode != 0:
        console.print("[red]Error:[/red] Git pull failed.")
        return 1
    if sub == "all":
        subprocess.run(["git", "-C", repo_path, "submodule"] + GITSUBOPT + ["sync"])
        subprocess.run(["git", "-C", repo_path, "submodule"] + GITSUBOPT + ["foreach", "--recursive", "git", "fetch"])
        subprocess.run(["git", "-C", repo_path, "submodule"] + GITSUBOPT + ["update", "--init", "--recursive"])
    copy_repo_to_local(RSYNC_MAPPING, HOSTNAME, os.path.expanduser(f"~/{DOTFILES_DIR}"), os.path.expanduser("~"), VERBOSE)
    console.print("[green]✅ Git pull completed[/green]")

def gitcommit(msg="Update dotfiles"):
    repo_path = os.path.expanduser(f"~/{DOTFILES_DIR}")
    subprocess.run(["git", "-C", repo_path, "add", "-A"])
    if subprocess.run(["git", "-C", repo_path, "diff", "--cached", "--quiet"], capture_output=True).returncode == 0:
        console.print("[yellow]ℹ️ No changes to commit[/yellow]")
        return 0
    result = subprocess.run(["git", "-C", repo_path, "commit", "-m", msg] + GITOPT)
    if result.returncode == 0:
        console.print(f"[green]✅ Committed: '{msg}'[/green]")
    else:
        console.print("[red]❌ Commit failed[/red]")

def gitpush():
    repo_path = os.path.expanduser(f"~/{DOTFILES_DIR}")
    result = subprocess.run(["git", "-C", repo_path, "push"] + GITOPT)
    if result.returncode == 0:
        console.print("[green]✅ Pushed to remote[/green]")
    else:
        console.print("[red]❌ Push failed — pull first[/red]")
        return 1

def initlocal():
    repo_path = os.path.expanduser(f"~/{DOTFILES_DIR}")
    subprocess.run(["git", "-C", repo_path, "submodule"] + GITSUBOPT + ["update", "--init", "--recursive"])

def validhosttype(chktype, target):
    chk = DSHOST if not target else target
    if not chk:
        console.print("*** Host not specified ***")
        sys.exit(1)
    hk = normalize_host(chk)
    # Assuming jq equivalent; implement with json
    with open(HOSTS_JSON, 'r') as f:
        data = json.load(f)
    host_data = data.get("hosts", {}).get(hk, {})
    if not (host_data.get("git") == chktype or chktype == ""):
        console.print(f"*** {chk} not found for {chktype} ***")
        sys.exit(1)

def validhost(target):
    chk = DSHOST if not target else target
    if not chk:
        console.print("*** Host not specified ***")
        sys.exit(1)
    hk = normalize_host(chk)
    with open(HOSTS_JSON, 'r') as f:
        data = json.load(f)
    if hk not in data.get("hosts", {}):
        console.print(f"*** {chk} not in config ***")
        sys.exit(1)

def gethosts(chktype):
    chk = DSHOST
    # Implement get_hosts_list equivalent
    hosts = []  # Placeholder; need to implement based on json_helper
    if VERBOSE:
        console.print(f"[cyan]*** Hosts for {chktype}: ***[/cyan]\n{hosts}")
    return hosts

def allhosts():
    gitremote("all", "pull", "all")

def run_build():
    script_dir = Path(__file__).parent
    build_script = script_dir / "build.py"
    if not build_script.exists() or not os.access(build_script, os.X_OK):
        console.print(f"[red]Error:[/red] build.py not found in {script_dir}")
        sys.exit(1)
    result = subprocess.run([sys.executable, str(build_script)] + BUILD_FLAGS)
    return result.returncode

def checkupdate():
    getgitorigin()
    repo_path = os.path.expanduser(f"~/{DOTFILES_DIR}")
    subprocess.run(["git", "-C", repo_path, "fetch", "--quiet"])
    # Determine remote branch
    result = subprocess.run(["git", "-C", repo_path, "symbolic-ref", "refs/remotes/origin/HEAD"], capture_output=True, text=True)
    remote_branch = result.stdout.strip() if result.returncode == 0 else "origin/main"
    local_head = subprocess.run(["git", "-C", repo_path, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    remote_head = subprocess.run(["git", "-C", repo_path, "rev-parse", remote_branch], capture_output=True, text=True).stdout.strip()
    if local_head == remote_head:
        console.print("[green]✅ Local repository is up to date with remote.[/green]")
        sys.exit(0)
    elif subprocess.run(["git", "-C", repo_path, "merge-base", "--is-ancestor", local_head, remote_head], capture_output=True).returncode == 0:
        console.print("[red]Error:[/red] Local repository is behind remote.")
        sys.exit(1)
    elif subprocess.run(["git", "-C", repo_path, "merge-base", "--is-ancestor", remote_head, local_head], capture_output=True).returncode == 0:
        console.print("[yellow]Warning:[/yellow] Local repository is ahead of remote.")
        sys.exit(0)
    else:
        console.print("[red]Error:[/red] Local and remote repositories have diverged.")
        sys.exit(1)

def push():
    getgitorigin()
    repo_path = os.path.expanduser(f"~/{DOTFILES_DIR}")
    subprocess.run(["git", "-C", repo_path, "fetch", "--quiet"])
    result = subprocess.run(["git", "-C", repo_path, "symbolic-ref", "refs/remotes/origin/HEAD"], capture_output=True, text=True)
    remote_branch = result.stdout.strip() if result.returncode == 0 else "origin/main"
    local_head = subprocess.run(["git", "-C", repo_path, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    remote_head = subprocess.run(["git", "-C", repo_path, "rev-parse", remote_branch], capture_output=True, text=True).stdout.strip()
    if local_head == remote_head:
        console.print("[green]✅ Local repository is up to date with remote.[/green]")
    elif subprocess.run(["git", "-C", repo_path, "merge-base", "--is-ancestor", local_head, remote_head], capture_output=True).returncode == 0:
        console.print("[yellow]⚠️ Local repository is behind remote, pulling first...[/yellow]")
        if not subprocess.run(["git", "-C", repo_path, "diff", "--quiet"], capture_output=True).returncode == 0 or not subprocess.run(["git", "-C", repo_path, "diff", "--cached", "--quiet"], capture_output=True).returncode == 0:
            console.print("[yellow]⚠️ Local changes detected — committing before pull[/yellow]")
            gitcommit("Auto-commit before git pull")
        subprocess.run(["git", "-C", repo_path, "rebase", "--abort"], capture_output=True)
        if subprocess.run(["git", "-C", repo_path, "pull", "--rebase"] + GITOPT).returncode != 0:
            console.print("[yellow]⚠️ Pull with rebase failed, trying stash and pull...[/yellow]")
            subprocess.run(["git", "-C", repo_path, "stash", "push", "-m", "Auto-stash before pull"])
            if subprocess.run(["git", "-C", repo_path, "pull", "--rebase"] + GITOPT).returncode != 0:
                console.print("[red]Error:[/red] Git pull failed even after stashing, aborting push.")
                subprocess.run(["git", "-C", repo_path, "stash", "pop"])
                sys.exit(1)
            console.print("[green]✅ Pull succeeded after stashing[/green]")
            subprocess.run(["git", "-C", repo_path, "stash", "pop"])
    else:
        console.print("[yellow]⚠️ Local repository is ahead of remote or diverged.[/yellow]")
    copy_local_to_repo(RSYNC_MAPPING, HOSTNAME, os.path.expanduser("~"), os.path.expanduser(f"~/{DOTFILES_DIR}"), VERBOSE)
    gitcommit()
    gitpush()

# CLI
def options():
    global VERBOSE, SERVER, ACTION, DOTFILES_DIR, CONFIG, BUILD_FLAGS, REMOTE_COMMAND
    parser = argparse.ArgumentParser(description="dotsync - Sync your dotfiles safely", add_help=False)
    parser.add_argument('-h', action='store_true')
    parser.add_argument('-H', metavar='HOST')
    parser.add_argument('-K', action='store_true')
    parser.add_argument('-v', action='store_true')
    parser.add_argument('-V', action='store_true')
    parser.add_argument('-I', action='store_true')
    parser.add_argument('-L', nargs='?', const='')
    parser.add_argument('-u', action='store_true')
    parser.add_argument('-U', action='store_true')
    parser.add_argument('-P', action='store_true')
    parser.add_argument('-A', action='store_true')
    parser.add_argument('-a', action='store_true')
    parser.add_argument('-l', action='store_true')
    parser.add_argument('-d', metavar='DIR')
    parser.add_argument('-f', metavar='FILE')
    parser.add_argument('-X', action='store_true')
    parser.add_argument('-c', '-g', metavar='CMD')
    parser.add_argument('-B', metavar='FLAGS')
    args = parser.parse_args()
    if args.h:
        usage()
        sys.exit(0)
    if args.H:
        SERVER = args.H
    if args.K:
        SSHOPT.extend(["-o", "StrictHostKeyChecking=no"])
    if args.v:
        VERBOSE = True
        GITOPT = ["-v"]
        GITSUBOPT = []
        DOTSYNCOPT = ["-v"]
    if args.V:
        console.print(f"dotsync {DOTSYNC_VERSION}")
        sys.exit(0)
    if args.I:
        ACTION = "init"
    if args.L is not None:
        ACTION = "link"
        BUILD_FLAGS = args.L.split() if args.L else []
    if args.u:
        ACTION = "pull"
    if args.U:
        ACTION = "pull"
        UPDATEOPT = ["all"]
    if args.P:
        ACTION = "push"
    if args.A:
        ACTION = "all"
        ALLOPT = ["all"]
    if args.a:
        ACTION = "all"
    if args.l:
        ACTION = "list"
    if args.d:
        DOTFILES_DIR = args.d
    if args.f:
        CONFIG = args.f
    if args.X:
        ACTION = "checkupdate"
    if args.c:
        ACTION = "shell"
        REMOTE_COMMAND = args.c
    if args.B:
        ACTION = "build"
        BUILD_FLAGS = args.B.split()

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
        if run_build() != 0:
            console.print("[red]*** build.py failed, aborting link ***[/red]")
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
        LOCALHOST = HOSTNAME
        if UPDATEOPT == ["all"]:
            for h in hosts:
                if is_skipped_host(h):
                    console.print(f"[yellow]Skipping predetermined host: {h}[/yellow]")
                    continue
                if "chroot" in h:
                    console.print(f"[yellow]Skipping non-remote host: {h}[/yellow]")
                    continue
                if h != LOCALHOST:
                    console.print(f"Pushing remote host: {h}")
                    run_remote_action(h, "push")
            console.print(f"Updating local host: {LOCALHOST}")
            gitpull("all")
        else:
            for h in hosts:
                if is_skipped_host(h):
                    console.print(f"[yellow]Skipping predetermined host: {h}[/yellow]")
                    continue
                if "chroot" in h:
                    console.print(f"[yellow]Skipping non-remote host: {h}[/yellow]")
                    continue
                if h == LOCALHOST:
                    console.print(f"Updating local host: {h}")
                    gitpull("")
                else:
                    console.print(f"Updating remote host: {h}")
                    run_remote_action(h, "pull")
        sys.exit(0)
    elif ACTION == "push":
        hosts = gethosts("git")
        LOCALHOST = HOSTNAME
        console.print(f"Pushing local host: {LOCALHOST}")
        push()
        for h in hosts:
            if is_skipped_host(h):
                console.print(f"[yellow]Skipping predetermined host: {h}[/yellow]")
                continue
            if "chroot" in h:
                console.print(f"[yellow]Skipping non-remote host: {h}[/yellow]")
                continue
            if h != LOCALHOST:
                console.print(f"Updating remote host: {h}")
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
        console.print(f"[red]Error:[/red] Unknown action: {ACTION}")
        usage()
        sys.exit(1)

def usage():
    console.print(f"[cyan]dotsync {DOTSYNC_VERSION} - Sync your dotfiles safely[/cyan]\n")
    console.print("[green]Actions:[/green]")
    console.print("  [yellow]-l[/yellow]          List configured hosts and dotfiles")
    console.print("  [yellow]-I[/yellow]          Initialise a machine using dotsync")
    console.print("  [yellow]-L[/yellow]          Symlink available dotfiles into $HOME")
    console.print("  [yellow]-C[/yellow]          Clean broken symlinks")
    console.print("  [yellow]-u[/yellow]          Update to latest dotfiles (git only)")
    console.print("  [yellow]-U[/yellow]          Update to latest dotfiles including submodules (git only)")
    console.print("  [yellow]-P[/yellow]          Push any local changes to the repo (git only)")
    console.print("  [yellow]-c CMD[/yellow]      Run arbitrary shell command on all known machines")
    console.print("  [yellow]-g CMD[/yellow]      Run shell command on git-configured hosts\n")
    console.print("[green]Remote hosts:[/green]")
    console.print("  [yellow]-H HOST[/yellow]     Target host (or ALL)")
    console.print("  [yellow]-K[/yellow]          Automatically accept unknown hosts in known_hosts\n")
    console.print("[green]Update everything:[/green]")
    console.print("  [yellow]-a[/yellow]          Update dotfiles on all known hosts")
    console.print("  [yellow]-A[/yellow]          Update dotfiles and submodules on all known hosts\n")
    console.print("[green]Extras:[/green]")
    console.print("  [yellow]-d DIR[/yellow]      Dotfiles directory (default: ~/.dotfiles)")
    console.print("  [yellow]-f FILE[/yellow]     Config file (default: ~/.dotfiles/.dotsyncrc.json)")
    console.print("  [yellow]-v[/yellow]          Verbose output")
    console.print("  [yellow]-V[/yellow]          Show version")
    console.print("  [yellow]-h[/yellow]          Show this help message\n")
    console.print("[red]WARNING:[/red] Using -I, -U, -A can overwrite files on remote hosts. Use with care.")

def listconfig():
    console.print(f"[cyan]dotsync {DOTSYNC_VERSION} configuration:[/cyan]\n")
    getgitorigin()
    if ORIGIN:
        console.print(f"[green]Origin Git server:[/green] {ORIGIN}\n")
    console.print("[green]Configured git hosts:[/green]")
    hosts = gethosts("git")
    if hosts:
        for h in hosts:
            if h == HOSTNAME:
                console.print(f"  [yellow]{h}[/yellow] [cyan](current)[/cyan]")
            else:
                console.print(f"  [yellow]{h}[/yellow]")
        console.print(f"  [yellow]{HOSTNAME}[/yellow] [cyan](current)[/cyan]")
        console.print()
    console.print("[green]Configured dotfiles (from rsync mapping):[/green]")
    # Implement extract_mapping
    mappings = []  # Placeholder
    for line in mappings:
        if not line or line == "null":
            continue
        src, dst = line.split(':', 1)
        if not dst or dst == "null":
            dst = "[red](none)[/red]"
        else:
            dst = f"$HOME/{dst}"
        console.print(f"  [yellow]$DOTFILES/{src}[/yellow] -> [cyan]{dst}[/cyan]")
    console.print()
    srcfiles = getfiles()
    if srcfiles:
        console.print("[green]Configured dotfiles (from config):[/green]")
        for file in srcfiles:
            src, dst = file.split(':', 1)
            if not dst or dst in ["None", "null"]:
                dst = "[red](none)[/red]"
            else:
                dst = f"$HOME/{dst}"
            console.print(f"  [yellow]$DOTFILES/{src}[/yellow] -> [cyan]{dst}[/cyan]")
        console.print()

# Entry point
if __name__ == "__main__":
    checknotroot()
    options()
    getconfig()
    checkdirs()
    doaction()
