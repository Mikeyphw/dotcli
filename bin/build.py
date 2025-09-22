#!/usr/bin/env python3
import os
import sys
import argparse
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
import subprocess
import json

HOME = os.environ["HOME"]
DOTFILES_DIR = Path(HOME) / ".dotfiles"
DOTSYNCDIR = DOTFILES_DIR / "bin"
MAPPINGFILE = DOTSYNCDIR / "mappings.json"   # changed extension to .json
CONFIGFILE = DOTSYNCDIR / "dotsyncrc.json"           # changed extension to .json
STATEFILE = DOTSYNCDIR / "dotsync.state"
BACKUPDIR = DOTSYNCDIR / "backups"

HOSTS = {
    "mike_550XDA": "pc",
    "termux": "termux",
    "chroot-env": "chroot", 
    "manjaro_chroot": "manjaro"
}

VERBOSE = False
DRY_RUN = False
FORCE = False
UPDATE = False

HELPER_SCRIPT = Path(__file__).parent / "json_helper.py"  # updated helper script name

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

def normalize_host(hostname: str) -> str:
    """Normalize hostname like the Bash version: replace '.' and '-' with '_'"""
    return hostname.replace(".", "_").replace("-", "_")

def get_hostfolder() -> str:
    """Return the host folder to use for state/mappings"""
    env = os.environ.get("HOSTFOLDER")
    if env:
        return env
    import socket
    return normalize_host(socket.gethostname())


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
    host_folder = HOSTS.get(hostname)
    if not host_folder:
        warn(f"Unrecognized hostname: {hostname}")
        sys.exit(1)
    hostkey = hostname.replace("-", "_")  # normalize with underscore to match helper
    zshrc_file = DOTFILES_DIR / host_folder / "zshrc.sh"
    log(f"Detected host: {hostname} → folder: {host_folder}")
    return hostname, host_folder, hostkey, zshrc_file

# --- State generation ---
def get_statefile():
    """Return the single state file path in $HOME."""
    return Path(HOME) / ".dotsync_state.json"


def generate_state(hostfolder=None):
    """Generate a combined state dict with 'common' and current hostfolder keys."""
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

    # Log current hostfolder and common folder state
    log(f"Current hostfolder: {hostfolder}")
    log(f"Common folder files count: {len(state.get('common', []))}")
    return state


def save_state(hostfolder=None):
    """Save combined state for common and current hostfolder into single state file."""
    if hostfolder is None:
        hostfolder = get_hostfolder()

    statefile = get_statefile()

    if DRY_RUN:
        log("Dry run: state file not updated")
        return

    tmp_state = generate_state(hostfolder)

    # --- MIGRATION STEP ---
    def normalize(val):
        if isinstance(val, str):  # old newline format
            return val.splitlines()
        return val

    tmp_state = {key: normalize(val) for key, val in tmp_state.items()}

    statefile.write_text(
        json.dumps(tmp_state, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    )
    log(f"Saved combined state to {statefile} for host '{hostfolder}'")

def checkshouldrun(hostfolder=None):
    """Decide if sync should run by comparing state files."""
    if hostfolder is None:
        hostfolder = get_hostfolder()

    statefile = get_statefile()  # <-- no argument here

    if FORCE:
        log("Force flag set — will run")
        return True
    if not all(f.exists() for f in [MAPPINGFILE, CONFIGFILE, statefile]):
        log("Missing mapping/config/state file — will run")
        return True

    try:
        current_state_json = json.loads(statefile.read_text())
    except Exception as e:
        log(f"Failed to read state file {statefile} as JSON: {e}")
        return True

    def normalize(val):
        if isinstance(val, str):  # old newline format
            return val.splitlines()
        return val

    current_state_json = {key: normalize(val) for key, val in current_state_json.items()}
    tmp_state = generate_state(hostfolder)

    if tmp_state.get("common") != current_state_json.get("common"):
        log("Detected changes in common — will run")
        return True
    if tmp_state.get(hostfolder) != current_state_json.get(hostfolder):
        log(f"Detected changes in host folder '{hostfolder}' — will run")
        return True

    log("No changes detected — skipping")
    return False

# --- Backup ---
def backup_files():
    if not BACKUPDIR.exists() and not DRY_RUN:
        BACKUPDIR.mkdir(parents=True, exist_ok=True)
        log(f"Created backup dir {BACKUPDIR}")
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for file in [MAPPINGFILE, CONFIGFILE]:
        if file.exists() and not DRY_RUN:
            shutil.move(file, BACKUPDIR / f"{file.name}.bak.{timestamp}")
            log(f"Moved {file} → {BACKUPDIR}")

# --- Target directories ---
def ensuretargetdirs():
    paths = [
        Path.home() / ".local/bin",
        #Path.home() / ".local/bin/common",
        Path.home() / ".local/share/zinit/completions",
        Path.home() / ".common-env",
    ]
    for path in paths:
        if not path.exists() and not DRY_RUN:
            path.mkdir(parents=True, exist_ok=True)
            log(f"Created target dir {path}")

# --- Special mappings ---
def handlespecialmapping(entry, hostfolder=None, dry_run=True):
    rel = entry.relative_to(DOTFILES_DIR).as_posix()

    # === 🚫 Rule: Never map sourcing folders themselves ===
    if entry.is_dir() and rel.endswith("/sourcing"):
        return None

    # === ✅ Rule: Map bin folder ===
    if entry.is_dir() and rel.endswith("/bin"):
        name = "common" if hostfolder is None else "specific"
        return f".local/bin/{name}"

    # === ✅ Rule: Map completions folder ===
    if entry.is_dir() and rel.endswith("/completions"):
        name = "common" if hostfolder is None else "specific"
        return f".completions/{name}"

    # === ✅ Rule: Files inside bin folders ===
    if entry.is_file() and "/bin/" in rel:
        name = "common" if hostfolder is None else "specific"
        if not dry_run and not os.access(entry, os.X_OK):
            entry.chmod(entry.stat().st_mode | 0o111)
        return f".local/bin/{name}/{entry.name}"

    # === ✅ Rule: Files inside completions folders ===
    if entry.is_file() and "/completions/" in rel:
        name = "common" if hostfolder is None else "specific"
        return f".completions/{name}/{entry.name}"

    # === ✅ Rule: Files inside sourcing folders ===
    if entry.is_file() and "/sourcing/" in rel:
        if rel.startswith("common/sourcing/"):
            return f".common-env/{entry.name}"
        else:
            return entry.name  # Flattened, direct to $HOME

    # === 🔁 Default: use original relative path ===
    return rel
def ensure_zshrc_sourcing(zshrc_path, sourcing_rel_path):
    """
    Ensure that the zshrc file sources the sourcing_rel_path file at the very beginning.
    Avoid duplicate sourcing lines.
    """
    if DRY_RUN:
        log(f"Dry run: would ensure sourcing in {zshrc_path}")
        return

    if not zshrc_path.exists():
        zshrc_path.write_text("")
        log(f"Created missing zshrc file {zshrc_path}")

    # Fix: add .dotfiles prefix and check file existence before sourcing
    sourcing_line = f'[[ -f "$HOME/.dotfiles/{sourcing_rel_path}" ]] && source "$HOME/.dotfiles/{sourcing_rel_path}"'

    lines = zshrc_path.read_text().splitlines()

    if any(line.strip() == sourcing_line for line in lines):
        if lines and lines[0].strip() == sourcing_line:
            log(f"Sourcing line already first line in {zshrc_path}")
            return
        # Move existing sourcing line to top
        lines = [line for line in lines if line.strip() != sourcing_line]
        lines.insert(0, sourcing_line)
        zshrc_path.write_text("\n".join(lines) + "\n")
        log(f"Moved sourcing line to top in {zshrc_path}")
    else:
        # Insert sourcing line at top
        lines.insert(0, sourcing_line)
        zshrc_path.write_text("\n".join(lines) + "\n")
        log(f"Inserted sourcing line at top in {zshrc_path}")
# --- Build mapping (optimized for parent folder) ---
def buildmappingfile():
    ensuretargetdirs()

    # Load existing mapping if present
    if MAPPINGFILE.exists():
        existing_mapping = loadjsonvia_helper(MAPPINGFILE)
    else:
        existing_mapping = {"files": {}, "hosts": {}}

    # Prepare new scan results
    new_files = {}
    new_hosts = {}

    mapped_parents = set()  # Tracks parent folders that are mapped

    def should_include(entry):
        rel_parts = entry.relative_to(DOTFILES_DIR).parts
        for i in range(1, len(rel_parts)):
            parent = "/".join(rel_parts[:i])
            if parent in mapped_parents:
                return False
        return True

    # Scan common files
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

    # Scan hosts files
    for host, folder in HOSTS.items():
        hostkey = host.replace("-", "_")
        host_dir = DOTFILES_DIR / folder
        if not host_dir.exists():
            continue
        new_hosts.setdefault(hostkey, {})
        for entry in sorted(host_dir.rglob("*")):
            if not entry.exists() or not should_include(entry):
                continue
            target = handlespecialmapping(entry, hostfolder=folder)
            if target:
                rel_key = entry.relative_to(DOTFILES_DIR).as_posix()
                new_hosts[hostkey][rel_key] = target
                if entry.is_dir():
                    mapped_parents.add(rel_key)

    # --- Corrected merging logic ---

    # Start with a copy of existing files mapping
    merged_files = dict(existing_mapping.get("files", {}))
    # Add new keys only if they don't exist
    for k, v in new_files.items():
        if k not in merged_files:
            merged_files[k] = v

    # Similarly for hosts
    merged_hosts = {}
    existing_hosts = existing_mapping.get("hosts", {})
    for hostkey, new_host_files in new_hosts.items():
        # Start with existing host files or empty dict
        merged_hosts[hostkey] = dict(existing_hosts.get(hostkey, {}))
        # Add new keys only if they don't exist
        for k, v in new_host_files.items():
            if k not in merged_hosts[hostkey]:
                merged_hosts[hostkey][k] = v

    mapping = {
        "files": merged_files,
        "hosts": merged_hosts
    }

    # Add the generated sourcing file with null value for each host
    for hostkey, folder in ((host.replace("-", "_"), folder) for host, folder in HOSTS.items()):
        sourcing_path = (DOTFILES_DIR / folder / "sourcing.sh").relative_to(DOTFILES_DIR).as_posix()
        if hostkey in mapping["hosts"]:
            if sourcing_path not in mapping["hosts"][hostkey]:
                mapping["hosts"][hostkey][sourcing_path] = None
        else:
            mapping["hosts"][hostkey] = {sourcing_path: None}

    if DRY_RUN:
        print(json.dumps(mapping, indent=2))
    else:
        writejsonvia_helper(mapping, MAPPINGFILE)
        log(f"Mapping file written to {MAPPINGFILE}")
# --- Build config ---
# --- Build config ---
def buildconfigfile():
    mapping = loadjsonvia_helper(MAPPINGFILE)

    # Get current host key dynamically
    _, _, hostkey, _ = detect_host()

    log(f"Mapping loaded: {mapping}")
    log(f"Mapping files: {mapping.get('files')}")
    log(f"Mapping hosts: {mapping.get('hosts')}")
    log(f"Mapping hosts {hostkey}: {mapping.get('hosts', {}).get(hostkey)}")

    config = {"dotfiles_dir": ".dotfiles", "files": {}, "hosts": {}}

    # Common files go under "files"
    for key, val in mapping.get("files", {}).items():
        config["files"][key] = val

    # Define IP, port, and home info for hosts
    host_info = {
        "mike_550XDA": {"ip": "192.168.15.15", "port": 22, "home": "/home/mike"},
        "termux": {"ip": "192.168.15.20", "port": 8022, "home": "/data/data/com.termux/files/home"},
        "chroot_env": {"ip": "192.168.15.20", "port": 8022, "home": "/home/mike"},
        "manjaro_chroot": {"ip": "192.168.15.15", "port": 22, "home": "/home/mike"},
    }

    # Host-specific files and additional keys
    for hostkey_inner, hostdata in mapping.get("hosts", {}).items():
        config["hosts"][hostkey_inner] = {}
        config["hosts"][hostkey_inner]["git"] = "ANY"
        config["hosts"][hostkey_inner]["files"] = hostdata

        # Add ip, port, and home if available
        if hostkey_inner in host_info:
            config["hosts"][hostkey_inner]["ip"] = host_info[hostkey_inner]["ip"]
            config["hosts"][hostkey_inner]["port"] = host_info[hostkey_inner]["port"]
            config["hosts"][hostkey_inner]["home"] = host_info[hostkey_inner]["home"]

    if DRY_RUN:
        print(json.dumps(config, indent=2))
    else:
        writejsonvia_helper(config, CONFIGFILE)
        log(f"Config file written to {CONFIGFILE}")

# --- Update sourcing lines ---
def write_sourcing_file_and_update_mapping(mapping, hostkey, hostfolder):
    # Destination sourcing file at root of hostfolder
    sourcing_file = DOTFILES_DIR / hostfolder / "sourcing.sh"

    # Collect all targets from mapping (common + current host only)
    entries = {}

    # Common files
    for key, val in mapping.get("files", {}).items():
        entries[key] = val

    # Current host files
    for key, val in mapping.get("hosts", {}).get(hostkey, {}).items():
        entries[key] = val

    # Add zsh-config.sh first (normal file inside common)
    zsh_config_path = DOTFILES_DIR / "common" / "zsh-config.sh"
    if zsh_config_path.exists():
        rel_zsh_config = zsh_config_path.relative_to(DOTFILES_DIR).as_posix()
        targets_to_source = [rel_zsh_config]
    else:
        rel_zsh_config = None
        targets_to_source = []

    # Add all mapped files from common and current host whose keys contain '/sourcing/'
    for key, target in entries.items():
        if target is None:
            continue
        if rel_zsh_config and key == rel_zsh_config:
            continue
        if "/sourcing/" in key:
            targets_to_source.append(target)

    # Remove duplicates while preserving order
    seen = set()
    unique_targets = []
    for t in targets_to_source:
        if t not in seen:
            unique_targets.append(t)
            seen.add(t)

    # Order unique_targets by file content:
    # 1) files containing 'export'
    # 2) files containing 'alias'
    # 3) rest

    def file_content_category(target):
        full_path = DOTFILES_DIR / target
        try:
            content = full_path.read_text()
        except Exception:
            return 3  # If can't read, put last
        if "export" in content:
            return 1
        if "alias" in content:
            return 2
        return 3

    # Keep zsh-config.sh first always
    first = unique_targets[0] if unique_targets else None
    rest = unique_targets[1:] if len(unique_targets) > 1 else []

    rest_sorted = sorted(rest, key=file_content_category)

    ordered_targets = []
    if first:
        ordered_targets.append(first)
    ordered_targets.extend(rest_sorted)

    # Compose sourcing lines
    sourcing_lines = [f'[[ ":$PATH:" != ":$HOME/.local/bin/common:" ]] && export PATH="$HOME/.local/bin/common:$PATH"',
        f'[[ ":$PATH:" != ":$HOME/.local/bin/specific:" ]] && export PATH="$HOME/.local/bin/specific:$PATH"']
    for target in ordered_targets:
        sourcing_lines.append(f'[[ -f "$HOME/{target}" ]] && source "$HOME/{target}"')

    sourcing_content = "\n".join(sourcing_lines) + "\n"

    if DRY_RUN:
        print(f"--- Sourcing file content ({sourcing_file}): ---")
        print(sourcing_content)
    else:
        sourcing_file.write_text(sourcing_content)
        log(f"Wrote sourcing lines to {sourcing_file}")

    # Add sourcing file to mapping with null value if not present
    rel_sourcing_path = sourcing_file.relative_to(DOTFILES_DIR).as_posix()
    if rel_sourcing_path not in mapping["files"]:
        mapping["files"][rel_sourcing_path] = None
        log(f"Added sourcing file {rel_sourcing_path} to mapping with null value")

    # Write updated mapping back
    if not DRY_RUN:
        writejsonvia_helper(mapping, MAPPINGFILE)
        log(f"Updated mapping file with sourcing file entry: {MAPPINGFILE}")

    # Ensure the host's zshrc.sh sources this sourcing.sh at the very beginning
    #zshrc_file = DOTFILES_DIR / hostfolder / "zshrc.sh"
    #ensure_zshrc_sourcing(zshrc_file, rel_sourcing_path)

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
                log(f"Deleted {file}")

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
        sys.exit(1)   # <-- added

if __name__ == "__main__":
    main()
