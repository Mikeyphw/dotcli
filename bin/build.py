#!/usr/bin/env python3
import os
import sys
import argparse
import shutil
from datetime import datetime
from pathlib import Path
import subprocess
import json

HOME = os.environ["HOME"]
DOTFILES_DIR = Path(HOME) / ".dotfiles"
DOTSYNCDIR = DOTFILES_DIR / "bin"
MAPPINGFILE = DOTSYNCDIR / "mappings.json"
CONFIGFILE = DOTSYNCDIR / "dotsyncrc.json"
STATEFILE = DOTSYNCDIR / "dotsync.state"
BACKUPDIR = DOTSYNCDIR / "backups"

VERBOSE = False
DRY_RUN = False
FORCE = False
UPDATE = False

HELPER_SCRIPT = Path(__file__).parent / "json_helper.py"
HOSTS_JSON = Path(__file__).parent / "hosts.json"

# --- Logging ---
def log(msg):
    if VERBOSE:
        print(f"\033[1;34m[DEBUG]\033[0m {msg}")

def info(msg):
    print(f"\033[1;32m[INFO]\033[0m {msg}")

def warn(msg):
    print(f"\033[1;33m[WARN]\033[0m {msg}")

# --- Helper commands ---
def runhelpercommand(args, input_str=None):
    cmd = [str(HELPER_SCRIPT)] + args
    result = subprocess.run(cmd, input=input_str, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Helper command failed: {' '.join(cmd)}\n{result.stderr.strip()}")
    if VERBOSE and result.stdout.strip():
        print(result.stdout)
    return result.stdout

def loadjsonvia_helper(path, query=""):
    output = runhelpercommand(["get_json", query, str(path)])
    return json.loads(output)

def writejsonvia_helper(data, path):
    json_str = json.dumps(data, indent=2)
    if VERBOSE:
        print("\033[1;34m[DEBUG]\033[0m JSON passed to helper write_json:")
        print(json_str)
    runhelpercommand(["write_json", str(path)], input_str=json_str)

# --- Host utils ---
def normalize_host(hostname: str) -> str:
    return hostname.replace(".", "_").replace("-", "_")

def get_hostfolder() -> str:
    env = os.environ.get("HOSTFOLDER")
    if env:
        return env
    import socket
    return normalize_host(socket.gethostname())

def load_hosts_json() -> dict:
    if not HOSTS_JSON.exists():
        warn(f"Missing hosts.json: {HOSTS_JSON}")
        sys.exit(1)
    try:
        return json.loads(HOSTS_JSON.read_text())
    except json.JSONDecodeError as e:
        warn(f"Invalid JSON in {HOSTS_JSON}: {e}")
        sys.exit(1)

# --- Argument parsing ---
def parse_args():
    global VERBOSE, DRY_RUN, FORCE, UPDATE
    parser = argparse.ArgumentParser()
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--update", action="store_true", help="Update mapping and config files unconditionally")
    args = parser.parse_args()
    VERBOSE = args.verbose
    DRY_RUN = args.dry_run
    FORCE = args.force
    UPDATE = args.update

# --- Host detection ---
def detect_host():
    hostname = os.environ.get("HOSTNAME") or os.uname().nodename.split(".")[0]
    norm = normalize_host(hostname)
    hosts_data = load_hosts_json()
    if norm not in hosts_data:
        warn(f"Unrecognized hostname: {hostname}")
        sys.exit(1)
    host_folder = norm
    zshrc_file = DOTFILES_DIR / host_folder / "zshrc.sh"
    log(f"Detected host: {hostname} → folder: {host_folder}")
    return hostname, host_folder, norm, zshrc_file

# --- State ---
def get_statefile():
    return Path(HOME) / ".dotsync_state.json"

def generate_state(hostfolder=None):
    if hostfolder is None:
        hostfolder = get_hostfolder()
    state = {}
    for folder in ["common", hostfolder]:
        base = DOTFILES_DIR / folder
        if not base.exists():
            state[folder] = []
            continue
        files = []
        for root, _, filenames in os.walk(base):
            for f in filenames:
                full = Path(root) / f
                try:
                    ts = int(full.stat().st_mtime)
                except FileNotFoundError:
                    continue
                files.append(f"{full} {ts}")
        state[folder] = files
    return state

def save_state(hostfolder=None):
    if hostfolder is None:
        hostfolder = get_hostfolder()
    statefile = get_statefile()
    if DRY_RUN:
        log("Dry run: state file not updated")
        return
    tmp_state = generate_state(hostfolder)
    def normalize(val):
        if isinstance(val, str):
            return val.splitlines()
        return val
    tmp_state = {key: normalize(val) for key, val in tmp_state.items()}
    statefile.write_text(json.dumps(tmp_state, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    log(f"Saved combined state to {statefile} for host '{hostfolder}'")

def checkshouldrun(hostfolder=None):
    if hostfolder is None:
        hostfolder = get_hostfolder()
    statefile = get_statefile()
    if FORCE:
        return True
    if not all(f.exists() for f in [MAPPINGFILE, CONFIGFILE, statefile]):
        return True
    try:
        current_state_json = json.loads(statefile.read_text())
    except Exception:
        return True
    def normalize(val):
        if isinstance(val, str):
            return val.splitlines()
        return val
    current_state_json = {key: normalize(val) for key, val in current_state_json.items()}
    tmp_state = generate_state(hostfolder)
    if tmp_state.get("common") != current_state_json.get("common"):
        return True
    if tmp_state.get(hostfolder) != current_state_json.get(hostfolder):
        return True
    return False

# --- Backup and target dirs ---
def backup_files():
    if not BACKUPDIR.exists() and not DRY_RUN:
        BACKUPDIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for file in [MAPPINGFILE, CONFIGFILE]:
        if file.exists() and not DRY_RUN:
            shutil.move(file, BACKUPDIR / f"{file.name}.bak.{timestamp}")

def ensuretargetdirs():
    paths = [
        Path.home() / ".local/bin",
        Path.home() / ".local/share/zinit/completions",
        Path.home() / ".common-env",
    ]
    for path in paths:
        if not path.exists() and not DRY_RUN:
            path.mkdir(parents=True, exist_ok=True)

# --- Special mappings ---
def handlespecialmapping(entry, hostfolder=None, dry_run=True):
    rel = entry.relative_to(DOTFILES_DIR).as_posix()
    if entry.is_dir() and rel.endswith("/sourcing"):
        return None
    if entry.is_dir() and rel.endswith("/bin"):
        name = "common" if hostfolder is None else "specific"
        return f".local/bin/{name}"
    if entry.is_dir() and rel.endswith("/completions"):
        name = "common" if hostfolder is None else "specific"
        return f".completions/{name}"
    if entry.is_file() and "/bin/" in rel:
        name = "common" if hostfolder is None else "specific"
        if not dry_run and not os.access(entry, os.X_OK):
            entry.chmod(entry.stat().st_mode | 0o111)
        return f".local/bin/{name}/{entry.name}"
    if entry.is_file() and "/completions/" in rel:
        name = "common" if hostfolder is None else "specific"
        return f".completions/{name}/{entry.name}"
    if entry.is_file() and "/sourcing/" in rel:
        if rel.startswith("common/sourcing/"):
            return f".common-env/{entry.name}"
        else:
            return entry.name
    return rel

# --- Build mapping ---
def buildmappingfile():
    """Build or merge the mappings.json file without overwriting existing keys."""
    ensuretargetdirs()
    hosts_data = load_hosts_json()

    # Load existing mapping if exists
    if MAPPINGFILE.exists():
        try:
            existing_mapping = loadjsonvia_helper(MAPPINGFILE)
        except Exception:
            warn(f"Invalid JSON in {MAPPINGFILE}, starting fresh.")
            existing_mapping = {"files": {}, "hosts": {}}
    else:
        existing_mapping = {"files": {}, "hosts": {}}

    new_files = {}
    new_hosts = {}
    mapped_parents = set()

    def should_include(entry):
        rel_parts = entry.relative_to(DOTFILES_DIR).parts
        for i in range(1, len(rel_parts)):
            parent = "/".join(rel_parts[:i])
            if parent in mapped_parents:
                return False
        return True

    # Common files
    common_dir = DOTFILES_DIR / "common"
    if common_dir.exists():
        for entry in sorted(common_dir.rglob("*")):
            if not entry.exists() or not should_include(entry):
                continue
            target = handlespecialmapping(entry, hostfolder="common")
            if target:
                rel_key = entry.relative_to(DOTFILES_DIR).as_posix()
                new_files[rel_key] = target
                if entry.is_dir():
                    mapped_parents.add(rel_key)

    # Host-specific files
    for hostkey in hosts_data.keys():
        host_dir = DOTFILES_DIR / hostkey
        if not host_dir.exists():
            continue
        new_hosts.setdefault(hostkey, {})
        for entry in sorted(host_dir.rglob("*")):
            if not entry.exists() or not should_include(entry):
                continue
            target = handlespecialmapping(entry, hostfolder=hostkey)
            if target:
                rel_key = entry.relative_to(DOTFILES_DIR).as_posix()
                new_hosts[hostkey][rel_key] = target
                if entry.is_dir():
                    mapped_parents.add(rel_key)

    # Merge logic: only add new keys
    def deep_merge(target, source):
        for k, v in source.items():
            if isinstance(v, dict) and isinstance(target.get(k), dict):
                deep_merge(target[k], v)
            elif k not in target:
                target[k] = v

    merged_mapping = {
        "files": dict(existing_mapping.get("files", {})),
        "hosts": dict(existing_mapping.get("hosts", {})),
    }
    deep_merge(merged_mapping["files"], new_files)
    deep_merge(merged_mapping["hosts"], new_hosts)

    # Ensure sourcing.sh is listed for every host
    for hostkey in hosts_data.keys():
        sourcing_path = (DOTFILES_DIR / hostkey / "sourcing.sh").relative_to(DOTFILES_DIR).as_posix()
        if hostkey not in merged_mapping["hosts"]:
            merged_mapping["hosts"][hostkey] = {}
        if sourcing_path not in merged_mapping["hosts"][hostkey]:
            merged_mapping["hosts"][hostkey][sourcing_path] = None

    # Output
    if DRY_RUN:
        print(json.dumps(merged_mapping, indent=2))
    else:
        writejsonvia_helper(merged_mapping, MAPPINGFILE)

# --- Build config ---
def buildconfigfile():
    mapping = loadjsonvia_helper(MAPPINGFILE)
    _, _, hostkey, _ = detect_host()
    config = {"dotfiles_dir": ".dotfiles", "files": {}, "hosts": {}}
    for key, val in mapping.get("files", {}).items():
        config["files"][key] = val
    hosts_info = load_hosts_json()
    for hostkey_inner, hostdata in mapping.get("hosts", {}).items():
        config["hosts"][hostkey_inner] = {"git": "ANY", "files": hostdata}
        if hostkey_inner in hosts_info:
            config["hosts"][hostkey_inner].update(hosts_info[hostkey_inner])
    if DRY_RUN:
        print(json.dumps(config, indent=2))
    else:
        writejsonvia_helper(config, CONFIGFILE)

# --- Update sourcing ---
def write_sourcing_file_and_update_mapping(mapping, hostkey, hostfolder):
    sourcing_file = DOTFILES_DIR / hostfolder / "sourcing.sh"
    entries = {}
    for key, val in mapping.get("files", {}).items():
        entries[key] = val
    for key, val in mapping.get("hosts", {}).get(hostkey, {}).items():
        entries[key] = val
    zsh_config_path = DOTFILES_DIR / "common" / "zsh-config.sh"
    if zsh_config_path.exists():
        rel_zsh_config = zsh_config_path.relative_to(DOTFILES_DIR).as_posix()
        targets_to_source = [rel_zsh_config]
    else:
        rel_zsh_config = None
        targets_to_source = []
    for key, target in entries.items():
        if target is None:
            continue
        if rel_zsh_config and key == rel_zsh_config:
            continue
        if "/sourcing/" in key:
            targets_to_source.append(target)
    seen = set()
    unique_targets = []
    for t in targets_to_source:
        if t not in seen:
            unique_targets.append(t)
            seen.add(t)
    def file_content_category(target):
        full_path = DOTFILES_DIR / target
        try:
            content = full_path.read_text()
        except Exception:
            return 3
        if "export" in content:
            return 1
        if "alias" in content:
            return 2
        return 3
    first = unique_targets[0] if unique_targets else None
    rest = unique_targets[1:] if len(unique_targets) > 1 else []
    rest_sorted = sorted(rest, key=file_content_category)
    ordered_targets = []
    if first:
        ordered_targets.append(first)
    ordered_targets.extend(rest_sorted)
    sourcing_lines = [
        f'[[ ":$PATH:" != ":$HOME/.local/bin/common:" ]] && export PATH="$HOME/.local/bin/common:$PATH"',
        f'[[ ":$PATH:" != ":$HOME/.local/bin/specific:" ]] && export PATH="$HOME/.local/bin/specific:$PATH"',
    ]
    for target in ordered_targets:
        sourcing_lines.append(f'[[ -f "$HOME/{target}" ]] && source "$HOME/{target}"')
    sourcing_content = "\n".join(sourcing_lines) + "\n"
    if DRY_RUN:
        print(f"--- Sourcing file content ({sourcing_file}): ---")
        print(sourcing_content)
    else:
        sourcing_file.write_text(sourcing_content)
    rel_sourcing_path = sourcing_file.relative_to(DOTFILES_DIR).as_posix()
    if rel_sourcing_path not in mapping["files"]:
        mapping["files"][rel_sourcing_path] = None
    if not DRY_RUN:
        writejsonvia_helper(mapping, MAPPINGFILE)

# --- Main ---
def main():
    parse_args()
    hostname, hostfolder, hostkey, zshrc_file = detect_host()
    if UPDATE:
        info("Updating mapping and config files unconditionally...")
        buildmappingfile()
        buildconfigfile()
        mapping = loadjsonvia_helper(MAPPINGFILE)
        write_sourcing_file_and_update_mapping(mapping, hostkey, hostfolder)
        save_state(hostfolder)
        info("✓ Update complete.")
        info(f"→ Mapping file: {MAPPINGFILE}")
        info(f"→ Config file: {CONFIGFILE}")
        info(f"→ Sourcing updated in: {zshrc_file}")
        return
    if FORCE:
        for file in [MAPPINGFILE, CONFIGFILE, STATEFILE]:
            if file.exists():
                file.unlink()
    if checkshouldrun(hostfolder):
        info("Starting dotsync configuration...")
        buildmappingfile()
        buildconfigfile()
        mapping = loadjsonvia_helper(MAPPINGFILE)
        write_sourcing_file_and_update_mapping(mapping, hostkey, hostfolder)
        save_state(hostfolder)
        info("✓ Configuration complete.")
        info(f"→ Mapping file: {MAPPINGFILE}")
        info(f"→ Config file: {CONFIGFILE}")
        info(f"→ Sourcing updated in: {zshrc_file}")
    else:
        info("No changes detected. Nothing to do.")
        sys.exit(1)

if __name__ == "__main__":
    main()
