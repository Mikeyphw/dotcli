#!/usr/bin/env python3
"""dotsync v2.1.1 - Python translation of original Bash dotsync script.

This is a best-effort line-for-line behavior translation. It calls the existing
json_helper.py and shell tools (git, rsync, ssh) via subprocess as the original
script does. Some subtle shell behaviors were simplified for readability.

If you want this to be packaged as a module or to remove subprocess calls to
`json_helper.py` (by importing its logic), I can refactor further.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional

# --- Defaults ---
DOTSYNC_VERSION = "2.1.1"

HOME = Path.home()
DOTFILES_DIR = os.environ.get("DOTFILES_DIR", ".dotfiles")
DTF_CONFIG = os.environ.get("DTF_CONFIG", str(HOME / ".dotfiles/bin/dotsyncrc.json"))
BACKUPDIR = os.path.expanduser(os.path.join("~", ".backup", DOTFILES_DIR.lstrip('.')))
GITOPT = "-q"
GITSUBOPT = "--quiet"
DOTSYNCOPT = ""
UPDATEOPT = ""
ALLOPT = ""
REMOTEDSPATH = str(HOME / DOTFILES_DIR / "bin")
REMOTEBACKUPDIR = str(HOME / ".backup" / DOTFILES_DIR.lstrip('.'))
SYMLINK_RECORD = str(HOME / ".dotsync_symlinks")
TERMUX_HOSTNAME = "termux"
RSYNC_MAPPING = str(HOME / ".dotfiles/bin/rsync_files.json")

# Colors
RED = "\033[0;31m"
GREEN = "\033[0;32m"
YELLOW = "\033[0;33m"
BLUE = "\033[0;34m"
MAGENTA = "\033[0;35m"
CYAN = "\033[0;36m"
NC = "\033[0m"
TMPDIR = os.environ.get("TMPDIR", "/tmp")

# Script directory for local hosts.json
SCRIPT_DIR = Path(__file__).resolve().parent
HOSTS_JSON = SCRIPT_DIR / "hosts.json"

# Predetermined hosts to skip for -P and -U actions
SKIP_HOSTS = ("chroot", "manjaro")

# Default SSH options
SSHOPT = ""

VERBOSE = False
SERVER = ""
CLEAN = False
ACTION = None
REMOTE_COMMAND = None
BUILD_FLAGS = ""
ORIGIN = ""
HOSTNAME = os.uname().nodename
DSHOST = ""
SRCFILES = ""

# Path to helper script (keeps same semantics as bash version)
PYHELPER = str(HOME / DOTFILES_DIR / "bin/json_helper.py")

# ---------------- Helper wrappers around json_helper.py ------------------

def run_helper(*args: str, capture_output: bool = True) -> subprocess.CompletedProcess:
    cmd = [sys.executable, PYHELPER] + list(args)
    if VERBOSE:
        print(f"[DEBUG] Running helper: {' '.join(shlex.quote(c) for c in cmd)}")
    return subprocess.run(cmd, capture_output=capture_output, text=True)


def jsonq(path: str) -> str:
    out = run_helper("get_value", path, DTF_CONFIG)
    return out.stdout.strip()


def jsonjson(path: str) -> str:
    out = run_helper("get_json", path, DTF_CONFIG)
    return out.stdout


def normalize_host(h: str) -> str:
    out = run_helper("normalize_host", h)
    return out.stdout.strip()


def checknotroot() -> None:
    user = getpass.getuser()
    if user == "root":
        print(f"{RED}Error:{NC} Not running as root")
        sys.exit(1)

# is_skipped_host: similar matching as bash (prefix/suffix/equals)

def is_skipped_host(host: str) -> bool:
    for skip in SKIP_HOSTS:
        if host == skip or host.startswith(skip) or host.endswith(skip):
            return True
    return False

# Host details from hosts.json via helper

def gethostconn(host: str) -> str:
    p = run_helper("get_host_field", host, "user", str(HOSTS_JSON))
    user = p.stdout.strip()
    p2 = run_helper("get_host_field", host, "ip", str(HOSTS_JSON))
    ip = p2.stdout.strip()
    if user and user.lower() != "null":
        return f"{user}@{ip}"
    return ip


def gethostport(host: str) -> str:
    p = run_helper("get_host_field", host, "port", str(HOSTS_JSON))
    port = p.stdout.strip()
    return port or "22"


def gethostaddr(host: str) -> str:
    p = run_helper("get_host_field", host, "ip", str(HOSTS_JSON))
    ip = p.stdout.strip()
    port = gethostport(host)
    return f"{ip}:{port}"


def gethostip(host: str) -> str:
    conn = gethostconn(host)
    if "@" in conn:
        return conn.split("@", 1)[1]
    return conn

# Copy helpers

def copy_local_to_repo(host_key: Optional[str] = None) -> None:
    host_key = host_key or HOSTNAME
    args = ["copy_local_to_repo", RSYNC_MAPPING, host_key, str(HOME), str(HOME / DOTFILES_DIR)]
    if VERBOSE:
        args.append("--verbose")
    subprocess.run([sys.executable, PYHELPER] + args)


def copy_repo_to_local(host_key: Optional[str] = None) -> None:
    host_key = host_key or HOSTNAME
    args = ["copy_repo_to_local", RSYNC_MAPPING, host_key, str(HOME / DOTFILES_DIR), str(HOME)]
    if VERBOSE:
        args.append("--verbose")
    subprocess.run([sys.executable, PYHELPER] + args)

# --- Config & dotfiles ---

def getconfig() -> None:
    global DOTFILES_DIR, DOTFILES, BACKUPDIR, REMOTEDSPATH, REMOTEBACKUPDIR
    if not Path(DTF_CONFIG).exists() or Path(DTF_CONFIG).stat().st_size == 0:
        print(f"{RED}Error:{NC} {DTF_CONFIG} doesn't exist")
        sys.exit(1)
    dirv = jsonq("dotfiles_dir")
    if dirv:
        DOTFILES = dirv
        norm_dir = run_helper("normalize_host", DOTFILES).stdout.strip()
        BACKUPDIR = str(HOME / ".backup" / norm_dir)
        REMOTEDSPATH = f"{DOTFILES_DIR}/dotsync/bin"
        REMOTEBACKUPDIR = str(HOME / ".backup" / norm_dir)


def checkdirs() -> None:
    if not (HOME / DOTFILES_DIR).exists() and ACTION != "init":
        print(f"{RED}Error:{NC} {HOME}/{DOTFILES_DIR} doesn't exist, run dotsync -I")
        sys.exit(1)
    if not Path(BACKUPDIR).exists():
        Path(BACKUPDIR).mkdir(parents=True, exist_ok=True)


def getfiles() -> None:
    global SRCFILES
    chk = DSHOST or HOSTNAME
    host_key = run_helper("normalize_host", chk).stdout.strip()
    p = run_helper("get_files_lines", host_key, str(HOSTS_JSON))
    SRCFILES = p.stdout.strip().splitlines()
    if not SRCFILES:
        print(f"{YELLOW}Warning:{NC} No dotfiles found in {HOSTS_JSON}")
        sys.exit(1)


def getrealdotfile(input_spec: str) -> None:
    global SRCFILE, DSTFILE, DOTFILE, DOTFILE_DIR
    SRCFILE = input_spec.split(":", 1)[0]
    DSTFILE = input_spec.split(":", 1)[1] if ":" in input_spec else SRCFILE
    if SRCFILE == DSTFILE:
        DSTFILE = Path(SRCFILE).name
    DSTFILE = DSTFILE.replace("/d.", "/.")
    if DSTFILE.startswith("d."):
        DSTFILE = "." + DSTFILE[2:]

    REALFILE = ""
    host_variants = ["localhost", HOSTNAME, DSHOST or "", os.environ.get("DOMAIN", "")]
    for v in host_variants:
        if not v:
            continue
        norm_v = run_helper("normalize_host", v).stdout.strip()
        candidate = HOME / DOTFILES_DIR / f"{SRCFILE}.d" / norm_v
        if candidate.exists():
            REALFILE = str(candidate)
            break
    if not REALFILE:
        REALFILE = str(HOME / DOTFILES_DIR / SRCFILE)

    if REALFILE.startswith(str(HOME)) and DSTFILE.endswith(".sh"):
        DSTFILE = DSTFILE[:-3]

    DOTFILE = str(HOME / DSTFILE)
    DOTFILE_DIR = str(Path(DOTFILE).parent)

# symlink logic

def symlink() -> None:
    # Remove old symlinks recorded
    if Path(SYMLINK_RECORD).exists():
        with open(SYMLINK_RECORD) as f:
            for link in f:
                link = link.strip()
                if not link or link.startswith("#"):
                    continue
                try:
                    if Path(link).is_symlink():
                        Path(link).unlink()
                        if VERBOSE:
                            print(f"{MAGENTA}Removed old symlink:{NC} {link}")
                except Exception:
                    pass
    # Create new symlinks via helper
    hostname = DSHOST or HOSTNAME
    subprocess_args = [sys.executable, PYHELPER, "symlink_dotfiles", DTF_CONFIG, hostname, str(HOME / DOTFILES_DIR), BACKUPDIR, SYMLINK_RECORD]
    if VERBOSE:
        subprocess_args.append("--verbose")
    subprocess.run(subprocess_args)

# ---------------- Git / Remote actions ----------------

def termux_trigger(host: str) -> bool:
    conn = gethostconn(host)
    port = gethostport(host)
    addr = gethostip(host)
    trigger_out = Path(TMPDIR) / "trigger.out"
    send_cmd = str(HOME / ".dotfiles/common/bin/send_command")
    try:
        # Try to run send_command with a timeout
        with open(trigger_out, "w") as fo:
            proc = subprocess.Popen([send_cmd, "termux-wake-lock && sshd && exit 0"], stdout=fo, stderr=subprocess.DEVNULL)
            # give it a second to write
            time.sleep(1)
            # check for success text
        if trigger_out.exists() and trigger_out.read_text().find("Trigger sent") != -1:
            # wait up to 30s for ssh to become available
            for i in range(30):
                time.sleep(1)
                try:
                    subprocess.run(["ssh", "-p", str(port)] + (shlex.split(SSHOPT) if SSHOPT else []) + [conn, "date"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
                    return True
                except subprocess.SubprocessError:
                    continue
            return False
        else:
            return False
    finally:
        try:
            if trigger_out.exists():
                trigger_out.unlink()
        except Exception:
            pass


def is_termux_host(name: str) -> bool:
    return name == TERMUX_HOSTNAME


def is_chroot_host(name: str) -> bool:
    return "chroot" in name


def is_termux_related_host(name: str) -> bool:
    return is_termux_host(name) or is_chroot_host(name)


def run_remote_action(host: str, action: str) -> None:
    conn = gethostconn(host)
    port = gethostport(host)
    addr = gethostip(host)
    p = run_helper("get_host_field", host, "home", str(HOSTS_JSON))
    remote_home = p.stdout.strip() or "/home/mike"

    termux_host = is_termux_host(host)
    chroot_host = is_chroot_host(host) or (host == "manjaro")

    print(f"{CYAN}🔄 Rsyncing repo with {host}...{NC}")
    rsync_cmd = ["rsync", "-azc", "-e", f"ssh -p {port}", f"{HOME}/{DOTFILES_DIR}/", f"{conn}:{remote_home}/{DOTFILES_DIR}/"]
    subprocess.run(rsync_cmd)

    print(f"{CYAN}⚙️ Running dotsync -L --update on {host}...{NC}")
    run_cmd = f"cd {remote_home}/{DOTFILES_DIR} && dotsync -L --update {DOTSYNCOPT}"

    if chroot_host:
        chroot_path = run_helper("get_host_field", host, "chroot_path", str(HOSTS_JSON)).stdout.strip() or "/data/local/tmp/chrootubuntu/home/mike"
        run_cmd = f"su -c /data/local/tmp/start.sh -c 'cd {chroot_path}/{DOTFILES_DIR} && dotsync -L --update {DOTSYNCOPT}'"

    ssh_cmd = ["ssh", "-p", str(port)] + (shlex.split(SSHOPT) if SSHOPT else []) + [conn, run_cmd]
    try:
        subprocess.run(ssh_cmd, check=True)
    except subprocess.CalledProcessError:
        if is_termux_related_host(host):
            print(f"{YELLOW}Host {host} appears down, attempting Termux trigger...{NC}")
            if termux_trigger(host):
                print(f"{GREEN}Host {host} woke up, retrying...{NC}")
                subprocess.run(ssh_cmd)
            else:
                print(f"{RED}Failed to wake Termux host {host}{NC}")
        else:
            print(f"{YELLOW}Host {host} unreachable, skipping.{NC}")

# shellremote implementation

def shellremote(target: str) -> None:
    if target == "all":
        gethosts("git")
        hosts = HOSTS
    else:
        # assume target is a whitespace-separated list or single
        hosts = target.split()
    for h in hosts:
        conn = gethostconn(h)
        port = gethostport(h)
        addr = gethostip(h)
        if VERBOSE:
            print(f"{BLUE}Executing on {h} ({conn}){NC}")
        termux_host = is_termux_host(h)
        chroot_host = is_chroot_host(h)
        if chroot_host:
            remote_cmd = f"su -c /data/local/tmp/start.sh -c 'cd $HOME/{DOTFILES_DIR} && {REMOTE_COMMAND}'"
        else:
            remote_cmd = f"cd $HOME/{DOTFILES_DIR} && {REMOTE_COMMAND}"
        ssh_cmd = ["ssh", "-p", str(port)] + (shlex.split(SSHOPT) if SSHOPT else []) + [conn, remote_cmd]
        try:
            subprocess.run(ssh_cmd, check=True)
        except subprocess.CalledProcessError:
            if is_termux_related_host(h):
                print(f"{YELLOW}Host {h} appears down, attempting Termux trigger...{NC}")
                if termux_trigger(h):
                    print(f"{GREEN}Termux host {h} woke up, retrying shell command...{NC}")
                    subprocess.run(ssh_cmd)
                else:
                    print(f"{RED}Failed to wake Termux host {h}, skipping.{NC}")
            else:
                print(f"{YELLOW}Host {h} unreachable, skipping.{NC}")


def ssh_check_with_trigger(host: str) -> bool:
    conn = gethostconn(host)
    port = gethostport(host)
    ssh_cmd = ["ssh", "-p", str(port), "-o", "ConnectTimeout=2"] + (shlex.split(SSHOPT) if SSHOPT else []) + [conn, "date"]
    try:
        subprocess.run(ssh_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return True
    except subprocess.CalledProcessError:
        if is_termux_related_host(host):
            if termux_trigger(host):
                try:
                    subprocess.run(ssh_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
                    return True
                except subprocess.CalledProcessError:
                    return False
        return False

# gitremote: iterate git hosts and perform pull/init

def gitremote(target: str, action: str) -> None:
    getgitorigin()
    if target == "all":
        gethosts("git")
        hosts = HOSTS.split()
    else:
        hosts = target.split()

    for h in hosts:
        conn = gethostconn(h)
        port = gethostport(h)
        addr = gethostip(h)
        termux_host = is_termux_host(h)
        chroot_host = is_chroot_host(h)

        if ssh_check_with_trigger(h):
            if action == "pull":
                # Build remote script
                cmd = (
                    "set -e\n"
                    f"cd $HOME/{DOTFILES_DIR}\n"
                    "if ! git diff --quiet || ! git diff --cached --quiet; then\n"
                    "  echo 'Local changes detected — stashing before sync'\n"
                    "  git stash push -m 'Auto-stash before sync'\n"
                    "fi\n"
                    "git fetch --quiet\n"
                    "local_head=$(git rev-parse HEAD)\n"
                    "remote_head=$(git rev-parse origin/main)\n"
                    "if [ \"$local_head\" != \"$remote_head\" ]; then\n"
                    "  echo 'Remote changes detected — resetting local copy'\n"
                    "  git reset --hard origin/main --quiet\n"
                    "  echo 'Local copy updated'\n"
                    "else\n"
                    "  echo 'Local copy already up to date'\n"
                    "fi\n"
                    "if git stash list | grep -q 'Auto-stash before sync'; then\n"
                    "  echo 'Reapplying stashed changes...'\n"
                    "  if ! git stash pop; then\n"
                    "    echo 'Conflict during stash pop — manual resolution required'\n"
                    "    exit 1\n"
                    "  fi\n"
                    "  echo 'Stash reapplied successfully'\n"
                    "fi\n"
                    f"{REMOTEDSPATH}/dotsync -L {DOTSYNCOPT}\n"
                )
                if chroot_host:
                    chroot_path = run_helper("get_host_field", h, "chroot_path", str(HOSTS_JSON)).stdout.strip() or "/data/local/tmp/chrootubuntu/home/mike"
                    remote_cmd = f"su -c /data/local/tmp/start.sh -c \"{cmd}\""
                    ssh_exec = ["ssh", "-p", str(port)] + (shlex.split(SSHOPT) if SSHOPT else []) + [conn, remote_cmd]
                    subprocess.run(ssh_exec)
                else:
                    ssh_exec = ["ssh", "-p", str(port)] + (shlex.split(SSHOPT) if SSHOPT else []) + [conn, "bash -c '{}'".format(cmd.replace("\n", "\\n"))]
                    subprocess.run(ssh_exec)

            elif action == "init":
                init_cmd = (
                    "set -e\n"
                    f"[[ -e {DOTFILES_DIR} ]] && mkdir -p {REMOTEBACKUPDIR} && mv {DOTFILES_DIR} {REMOTEBACKUPDIR}.old\n"
                    "[[ -L $HOME/.ssh ]] && rm -f $HOME/.ssh\n"
                    f"git clone --recursive {ORIGIN} $HOME/{DOTFILES_DIR}\n"
                    f"{REMOTEDSPATH}/dotsync -d {DOTFILES_DIR} -I {DOTSYNCOPT}\n"
                    f"{REMOTEDSPATH}/dotsync -d {DOTFILES_DIR} -L {DOTSYNCOPT}\n"
                )
                if chroot_host:
                    chroot_path = run_helper("get_host_field", h, "chroot_path", str(HOSTS_JSON)).stdout.strip() or "/data/local/tmp/chrootubuntu/home/mike"
                    ssh_exec = ["ssh", "-p", str(port), "-t"] + (shlex.split(SSHOPT) if SSHOPT else []) + [conn, f"su -c /data/local/tmp/start.sh -c \"{init_cmd}\""]
                    subprocess.run(ssh_exec)
                else:
                    ssh_exec = ["ssh", "-p", str(port), "-t"] + (shlex.split(SSHOPT) if SSHOPT else []) + [conn, f"bash -c '{init_cmd}'"]
                    subprocess.run(ssh_exec)
        else:
            print(f"{YELLOW}Warning:{NC} Host {BLUE}{h}{NC} is down, skipping git operations.")

# getgitorigin

def getgitorigin() -> None:
    global ORIGIN
    repo = Path(HOME / DOTFILES_DIR)
    if (repo / ".git").exists():
        try:
            out = subprocess.check_output(["git", "-C", str(repo), "config", "--get", "remote.origin.url"], text=True).strip()
            ORIGIN = out
        except subprocess.CalledProcessError:
            ORIGIN = ""
    else:
        ORIGIN = ""

# gitpull, gitcommit, gitpush

def gitpull(sub: Optional[str] = None) -> None:
    getgitorigin()
    repo = HOME / DOTFILES_DIR
    # Commit local changes before pulling
    try:
        dirty = subprocess.call(["git", "-C", str(repo), "diff", "--quiet"]) != 0 or subprocess.call(["git", "-C", str(repo), "diff", "--cached", "--quiet"]) != 0
    except Exception:
        dirty = False
    if dirty:
        print(f"{YELLOW}⚠️ Local changes detected — committing before pull{NC}")
        gitcommit("Auto-commit before git pull")
    # Pull
    if subprocess.call(["git", "-C", str(repo), "pull", "--rebase", GITOPT]) != 0:
        print(f"{RED}Error:{NC} Git pull failed.")
        return
    if sub == "all":
        subprocess.call(["git", "-C", str(repo), "submodule", GITSUBOPT, "sync"])
        subprocess.call(["git", "-C", str(repo), "submodule", GITSUBOPT, "foreach", "--recursive", "git fetch"])
        subprocess.call(["git", "-C", str(repo), "submodule", GITSUBOPT, "update", "--init", "--recursive"])
    copy_repo_to_local(HOSTNAME)
    print(f"{GREEN}✅ Git pull completed{NC}")


def gitcommit(msg: Optional[str] = None) -> int:
    repo = HOME / DOTFILES_DIR
    subprocess.call(["git", "-C", str(repo), "add", "-A"])
    try:
        empty = subprocess.call(["git", "-C", str(repo), "diff", "--cached", "--quiet"]) == 0
    except Exception:
        empty = True
    if empty:
        print(f"{YELLOW}ℹ️ No changes to commit{NC}")
        return 0
    message = msg or "Update dotfiles"
    rc = subprocess.call(["git", "-C", str(repo), "commit", "-m", message] + (shlex.split(GITOPT) if GITOPT else []))
    if rc == 0:
        print(f"{GREEN}✅ Committed: '{message}'{NC}")
    else:
        print(f"{RED}❌ Commit failed{NC}")
    return rc


def gitpush() -> int:
    repo = HOME / DOTFILES_DIR
    rc = subprocess.call(["git", "-C", str(repo), "push"] + (shlex.split(GITOPT) if GITOPT else []))
    if rc == 0:
        print(f"{GREEN}✅ Pushed to remote{NC}")
        return 0
    else:
        print(f"{RED}❌ Push failed — pull first{NC}")
        return 1


def initlocal() -> None:
    repo = HOME / DOTFILES_DIR
    subprocess.call(["git", "-C", str(repo), "submodule"] + (shlex.split(GITSUBOPT) if GITSUBOPT else []) + ["update", "--init", "--recursive"])

# validhosttype and validhost

def validhosttype(chktype: str, hostarg: Optional[str] = None) -> None:
    chk = DSHOST or hostarg
    if not chk:
        print("*** Host not specified ***")
        sys.exit(1)
    hk = run_helper("normalize_host", chk).stdout.strip()
    # Use helper to check
    try:
        out = run_helper("get_json", f"hosts.{hk}", str(HOSTS_JSON))
        # naive check similar to jq predicate (git equality or empty)
        if chktype and not out.stdout:
            print(f"*** {chk} not found for {chktype} ***")
            sys.exit(1)
    except Exception:
        print(f"*** {chk} not found for {chktype} ***")
        sys.exit(1)


def validhost(hostarg: Optional[str] = None) -> None:
    chk = DSHOST or hostarg
    if not chk:
        print("*** Host not specified ***")
        sys.exit(1)
    hk = run_helper("normalize_host", chk).stdout.strip()
    try:
        out = run_helper("get_json", f"hosts.{hk}", str(HOSTS_JSON))
        if not out.stdout.strip():
            print(f"*** {chk} not in config ***")
            sys.exit(1)
    except Exception:
        print(f"*** {chk} not in config ***")
        sys.exit(1)

# gethosts

def gethosts(type_: str) -> None:
    global HOSTS
    chk = DSHOST or HOSTNAME
    p = run_helper("get_hosts_list", type_, chk, str(HOSTS_JSON))
    HOSTS = p.stdout.strip()
    if VERBOSE:
        print(f"{CYAN}*** Hosts for {type_}: ***{NC}\n{HOSTS}")


def allhosts() -> None:
    gitremote("all", "pull")

# Build runner

def run_build() -> None:
    script_dir = SCRIPT_DIR
    build_script = script_dir / "build.py"
    if not build_script.exists():
        print(f"{RED}Error:{NC} build.py not found in {script_dir}")
        sys.exit(1)
    subprocess.run([sys.executable, str(build_script)] + shlex.split(BUILD_FLAGS))

# checkupdate

def checkupdate() -> None:
    getgitorigin()
    subprocess.run(["git", "-C", str(HOME / DOTFILES_DIR), "fetch", "--quiet"])
    remote_branch = "origin/main"
    try:
        remote_head_branch = subprocess.check_output(["git", "-C", str(HOME / DOTFILES_DIR), "symbolic-ref", "refs/remotes/origin/HEAD"], text=True).strip()
        if remote_head_branch:
            remote_branch = remote_head_branch
    except subprocess.CalledProcessError:
        remote_branch = "origin/main"
    local_head = subprocess.check_output(["git", "-C", str(HOME / DOTFILES_DIR), "rev-parse", "HEAD"], text=True).strip()
    remote_head = subprocess.check_output(["git", "-C", str(HOME / DOTFILES_DIR), "rev-parse", remote_branch], text=True).strip()

    # compare
    if local_head == remote_head:
        print(f"{GREEN}✅ Local repository is up to date with remote.{NC}")
        sys.exit(0)
    elif subprocess.call(["git", "-C", str(HOME / DOTFILES_DIR), "merge-base", "--is-ancestor", local_head, remote_head]) == 0:
        print(f"{RED}Error:{NC} Local repository is behind remote.")
        sys.exit(1)
    elif subprocess.call(["git", "-C", str(HOME / DOTFILES_DIR), "merge-base", "--is-ancestor", remote_head, local_head]) == 0:
        print(f"{YELLOW}Warning:{NC} Local repository is ahead of remote.")
        sys.exit(0)
    else:
        print(f"{RED}Error:{NC} Local and remote repositories have diverged.")
        sys.exit(1)

# push() logic

def push_action() -> None:
    getgitorigin()
    subprocess.run(["git", "-C", str(HOME / DOTFILES_DIR), "fetch", "--quiet"])
    remote_branch = "origin/main"
    try:
        remote_head_branch = subprocess.check_output(["git", "-C", str(HOME / DOTFILES_DIR), "symbolic-ref", "refs/remotes/origin/HEAD"], text=True).strip()
        if remote_head_branch:
            remote_branch = remote_head_branch
    except subprocess.CalledProcessError:
        remote_branch = "origin/main"
    local_head = subprocess.check_output(["git", "-C", str(HOME / DOTFILES_DIR), "rev-parse", "HEAD"], text=True).strip()
    remote_head = subprocess.check_output(["git", "-C", str(HOME / DOTFILES_DIR), "rev-parse", remote_branch], text=True).strip()

    if local_head == remote_head:
        print(f"{GREEN}✅ Local repository is up to date with remote.{NC}")
    elif subprocess.call(["git", "-C", str(HOME / DOTFILES_DIR), "merge-base", "--is-ancestor", local_head, remote_head]) == 0:
        print(f"{YELLOW}⚠️ Local repository is behind remote, pulling first...{NC}")
        # commit local changes if any
        try:
            dirty = subprocess.call(["git", "-C", str(HOME / DOTFILES_DIR), "diff", "--quiet"]) != 0 or subprocess.call(["git", "-C", str(HOME / DOTFILES_DIR), "diff", "--cached", "--quiet"]) != 0
        except Exception:
            dirty = False
        if dirty:
            print(f"{YELLOW}⚠️ Local changes detected — committing before pull{NC}")
            gitcommit("Auto-commit before git pull")
        subprocess.call(["git", "-C", str(HOME / DOTFILES_DIR), "rebase", "--abort"], stderr=subprocess.DEVNULL)
        if subprocess.call(["git", "-C", str(HOME / DOTFILES_DIR), "pull", "--rebase", GITOPT]) != 0:
            print(f"{YELLOW}⚠️ Pull with rebase failed, trying stash and pull...{NC}")
            subprocess.call(["git", "-C", str(HOME / DOTFILES_DIR), "stash", "push", "-m", "Auto-stash before pull"])
            if subprocess.call(["git", "-C", str(HOME / DOTFILES_DIR), "pull", "--rebase", GITOPT]) != 0:
                print(f"{RED}Error:{NC} Git pull failed even after stashing, aborting push.")
                subprocess.call(["git", "-C", str(HOME / DOTFILES_DIR), "stash", "pop"])  # try to reapply
                sys.exit(1)
            print(f"{GREEN}✅ Pull succeeded after stashing{NC}")
            subprocess.call(["git", "-C", str(HOME / DOTFILES_DIR), "stash", "pop"]) or print(f"{YELLOW}Warning: Could not reapply stash cleanly, manual resolution needed.{NC}")
    else:
        print(f"{YELLOW}⚠️ Local repository is ahead of remote or diverged.{NC}")
    copy_local_to_repo(HOSTNAME)
    rc = gitcommit()
    if rc == 0:
        gitpush()

# CLI options parsing and mapping

def parse_options(argv: List[str]) -> None:
    global VERBOSE, SERVER, SSHOPT, ACTION, DOTFILES_DIR, DTF_CONFIG, BUILD_FLAGS, UPDATEOPT, REMOTE_COMMAND
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-h", action="store_true")
    parser.add_argument("-H", dest="server")
    parser.add_argument("-K", action="store_true")
    parser.add_argument("-v", action="store_true")
    parser.add_argument("-V", action="store_true")
    parser.add_argument("-I", action="store_true")
    parser.add_argument("-L", nargs="?", const="", dest="link_arg")
    parser.add_argument("-U", action="store_true")
    parser.add_argument("-u", action="store_true")
    parser.add_argument("-p", action="store_true")
    parser.add_argument("-P", action="store_true")
    parser.add_argument("-A", action="store_true")
    parser.add_argument("-a", action="store_true")
    parser.add_argument("-l", action="store_true")
    parser.add_argument("-d", dest="d")
    parser.add_argument("-f", dest="f")
    parser.add_argument("-X", action="store_true")
    parser.add_argument("-c", dest="c")
    parser.add_argument("-g", dest="g")
    parser.add_argument("-B", dest="B")

    args, extra = parser.parse_known_args(argv)
    if args.h:
        usage(); sys.exit(0)
    if args.server:
        SERVER = args.server
    if args.K:
        global SSHOPT
        SSHOPT = "-o StrictHostKeyChecking=no"
    if args.v:
        VERBOSE = True
        global GITOPT, GITSUBOPT, DOTSYNCOPT
        GITOPT = "-v"
        GITSUBOPT = ""
        DOTSYNCOPT = "-v"
    if args.V:
        print(f"dotsync {DOTSYNC_VERSION}")
        sys.exit(0)
    if args.I:
        ACTION = "init"
    if args.link_arg is not None:
        ACTION = "link"
        BUILD_FLAGS = args.link_arg or ""
    if args.U:
        ACTION = "pull"
        UPDATEOPT = "all"
    if args.u:
        ACTION = "pull"
    if args.p:
        ACTION = "push"
    if args.P:
        ACTION = "push"
    if args.A or args.a:
        ACTION = "all"
        ALLOPT = "all"
    if args.l:
        ACTION = "list"
    if args.d:
        DOTFILES_DIR = args.d
    if args.f:
        DTF_CONFIG = args.f
    if args.X:
        ACTION = "checkupdate"
    if args.c:
        ACTION = "shell"
        REMOTE_COMMAND = args.c
    if args.g:
        ACTION = "shell"
        REMOTE_COMMAND = args.g
    if args.B:
        ACTION = "build"
        BUILD_FLAGS = args.B


def usage() -> None:
    print(f"{CYAN}dotsync {DOTSYNC_VERSION} - Sync your dotfiles safely{NC}\n")
    print(f"{GREEN}Actions:{NC}")
    print("  -l          List configured hosts and dotfiles")
    print("  -I          Initialise a machine using dotsync")
    print("  -L          Symlink available dotfiles into $HOME")
    print("  -C          Clean broken symlinks")
    print("  -u          Update to latest dotfiles (git only)")
    print("  -U          Update to latest dotfiles including submodules (git only)")
    print("  -P          Push any local changes to the repo (git only)")
    print("  -c CMD      Run arbitrary shell command on all known machines")
    print("  -g CMD      Run shell command on git-configured hosts\n")
    print(f"{GREEN}Remote hosts:{NC}")
    print("  -H HOST     Target host (or ALL)")
    print("  -K          Automatically accept unknown hosts in known_hosts\n")
    print(f"{GREEN}Update everything:{NC}")
    print("  -a          Update dotfiles on all known hosts")
    print("  -A          Update dotfiles and submodules on all known hosts\n")
    print(f"{GREEN}Extras:{NC}")
    print("  -d DIR      Dotfiles directory (default: ~/.dotfiles)")
    print("  -f FILE     Config file (default: ~/.dotfiles/.dotsyncrc.json)")
    print("  -v          Verbose output")
    print("  -V          Show version")
    print("  -h          Show this help message\n")
    print(f"{RED}WARNING:{NC} Using -I, -U, -A can overwrite files on remote hosts. Use with care.")

# listconfig

def listconfig() -> None:
    print(f"{CYAN}dotsync {DOTSYNC_VERSION} configuration:{NC}\n")
    getgitorigin()
    if ORIGIN:
        print(f"{GREEN}Origin Git server:{NC} {ORIGIN}\n")
    print(f"{GREEN}Configured git hosts:{NC}")
    gethosts("git")
    if HOSTS:
        for h in HOSTS.split():
            if h == HOSTNAME:
                print(f"  {YELLOW}{h}{NC} {CYAN}(current){NC}")
            else:
                print(f"  {YELLOW}{h}{NC}")
        print(f"  {YELLOW}{HOSTNAME}{NC} {CYAN}(current){NC}\n")
    print(f"{GREEN}Configured dotfiles (from rsync mapping):{NC}")
    mappings_proc = run_helper("extract_mapping", RSYNC_MAPPING, HOSTNAME)
    mappings = mappings_proc.stdout.splitlines()
    for line in mappings:
        if not line or line == "null":
            continue
        src, dst = (line.split(":", 1) + [None])[:2]
        if not dst or dst == "null":
            dst = "(none)"
        src_path = f"$DOTFILES/{src}"
        dst_path = f"$HOME/{dst}" if dst != "(none)" else f"{RED}(none){NC}"
        print(f"  {YELLOW}{src_path}{NC} -> {CYAN}{dst_path}{NC}")
    print()

    getfiles()
    if SRCFILES:
        print(f"{GREEN}Configured dotfiles (from config):{NC}")
        for file in SRCFILES:
            if not file or file == "null":
                continue
            getrealdotfile(file)
            parts = file.split(":", 1)
            src = parts[0]
            dst = parts[1] if len(parts) > 1 else "(none)"
            if dst in ("None", "null", ""):
                dst = "(none)"
            src_path = f"$DOTFILES/{src}"
            dst_path = f"$HOME/{dst}" if dst != "(none)" else f"{RED}(none){NC}"
            print(f"  {YELLOW}{src_path}{NC} -> {CYAN}{dst_path}{NC}")
        print()

# doaction dispatcher

def doaction() -> None:
    global ACTION
    if ACTION == "init":
        if not SERVER:
            initlocal()
        else:
            gitremote(SERVER, "init")
        return
    if ACTION == "list":
        validhost(HOSTNAME)
        listconfig()
        return
    if ACTION == "link":
        validhost(HOSTNAME)
        run_build()
        symlink()
        return
    if ACTION == "shell":
        if not SERVER:
            SERVER = "all"
        shellremote(SERVER)
        return
    if ACTION == "pull":
        gethosts("git")
        LOCALHOST = HOSTNAME
        if UPDATEOPT == "all":
            for h in HOSTS.split():
                if is_skipped_host(h):
                    print(f"{YELLOW}Skipping predetermined host: {h}{NC}")
                    continue
                if h.startswith("chroot"):
                    print(f"{YELLOW}Skipping non-remote host: {h}{NC}")
                    continue
                if h != LOCALHOST:
                    print(f"Pushing remote host: {h}")
                    run_remote_action(h, "push")
            print(f"Updating local host: {LOCALHOST}")
            gitpull(UPDATEOPT)
        else:
            for h in HOSTS.split():
                if is_skipped_host(h):
                    print(f"{YELLOW}Skipping predetermined host: {h}{NC}")
                    continue
                if h.startswith("chroot"):
                    print(f"{YELLOW}Skipping non-remote host: {h}{NC}")
                    continue
                if h == LOCALHOST:
                    print(f"Updating local host: {h}")
                    gitpull(UPDATEOPT)
                else:
                    print(f"Updating remote host: {h}")
                    run_remote_action(h, "pull")
        return
    if ACTION == "push":
        gethosts("git")
        LOCALHOST = HOSTNAME
        print(f"Pushing local host: {LOCALHOST}")
        push_action()
        # if not local-only, update remotes
        for h in HOSTS.split():
            if is_skipped_host(h):
                print(f"{YELLOW}Skipping predetermined host: {h}{NC}")
                continue
            if h.startswith("chroot"):
                print(f"{YELLOW}Skipping non-remote host: {h}{NC}")
                continue
            if h != LOCALHOST:
                print(f"Updating remote host: {h}")
                run_remote_action(h, "pull")
        return
    if ACTION == "all":
        allhosts()
        return
    if ACTION == "build":
        run_build()
        return
    if ACTION == "checkupdate":
        checkupdate()
        return
    print(f"{RED}Error:{NC} Unknown action: {ACTION}")
    usage()
    sys.exit(1)

# signal handling

def _signal_handler(signum, frame):
    sys.exit(1)

signal.signal(signal.SIGINT, _signal_handler)

# Entry point

def main(argv: Optional[List[str]] = None) -> None:
    checknotroot()
    parse_options(argv or sys.argv[1:])
    getconfig()
    checkdirs()
    doaction()


if __name__ == '__main__':
    main()
