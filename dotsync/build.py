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
DOTSYNCDIR = DOTFILES_DIR / "dotsync"
MAPPINGFILE = DOTSYNCDIR / ".dotsync.mappings.json"   # changed extension to .json
CONFIGFILE = DOTSYNCDIR / ".dotsyncrc.json"           # changed extension to .json
STATEFILE = DOTSYNCDIR / ".dotsync.state"
BACKUPDIR = DOTSYNCDIR / "dotsync" / "backups"

HOSTS = {
    "mike-550XDA": "pc",
    "termux": "termux",
    "chroot-env": "chroot"
}

VERBOSE = False
DRY_RUN = False
FORCE = False
UPDATE = False

HELPER_SCRIPT = Path(__file__).parent / "dotsync_json_helper.py"  # updated helper script name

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
def generate_state():
    lines = []
    for folder in ["common"] + list(HOSTS.values()):
        folder_path = DOTFILES_DIR / folder
        if not folder_path.exists():
            continue
        for path in folder_path.rglob("*"):
            if path.is_file():
                try:
                    mtime = int(path.stat().st_mtime)
                    lines.append(f"{path} {mtime}")
                except FileNotFoundError:
                    continue
    return "\n".join(sorted(lines))

def checkshouldrun():
    if FORCE:
        log("Force flag set — will run")
        return True
    if not all(f.exists() for f in [MAPPINGFILE, CONFIGFILE, STATEFILE]):
        log("Missing mapping/config/state file — will run")
        return True
    tmpstate = generate_state()
    currentstate = STATEFILE.read_text()
    if tmpstate != currentstate:
        log("Detected changes — will run")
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
        Path.home() / ".local/bin/common",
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

    # Merge with existing mapping, preserving old values where keys exist
    merged_files = {}
    # Add keys present in new scan, preserve old value if exists
    for k, v in new_files.items():
        if k in existing_mapping.get("files", {}):
            merged_files[k] = existing_mapping["files"][k]
        else:
            merged_files[k] = v
    # Remove keys no longer present (keys in existing but not in new are dropped)

    merged_hosts = {}
    for hostkey, new_host_files in new_hosts.items():
        merged_hosts[hostkey] = {}
        old_host_files = existing_mapping.get("hosts", {}).get(hostkey, {})
        for k, v in new_host_files.items():
            if k in old_host_files:
                merged_hosts[hostkey][k] = old_host_files[k]
            else:
                merged_hosts[hostkey][k] = v
        # Keys in old_host_files but not in new_host_files are dropped

    # Compose final mapping
    mapping = {
        "files": merged_files,
        "hosts": merged_hosts
    }

    if DRY_RUN:
        print(json.dumps(mapping, indent=2))
    else:
        writejsonvia_helper(mapping, MAPPINGFILE)
        log(f"Mapping file written to {MAPPINGFILE}")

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

    # Define IP and port info for hosts
    host_ip_port = {
        "mike_550XDA": {"ip": "192.168.15.15", "port": 22},
        "termux": {"ip": "192.168.15.20", "port": 8022},
        "chroot_env": {"ip": "192.168.15.20", "port": 8022},
    }

    # Host-specific files and additional keys
    for hostkey_inner, hostdata in mapping.get("hosts", {}).items():
        config["hosts"][hostkey_inner] = {}
        config["hosts"][hostkey_inner]["git"] = "ANY"
        config["hosts"][hostkey_inner]["files"] = hostdata

        # Add ip and port if available
        if hostkey_inner in host_ip_port:
            config["hosts"][hostkey_inner]["ip"] = host_ip_port[hostkey_inner]["ip"]
            config["hosts"][hostkey_inner]["port"] = host_ip_port[hostkey_inner]["port"]

    if DRY_RUN:
        print(json.dumps(config, indent=2))
    else:
        writejsonvia_helper(config, CONFIGFILE)
        log(f"Config file written to {CONFIGFILE}")
# --- Update sourcing lines ---
def updatesourcinglines(zshrc_file):
    mapping = loadjsonvia_helper(MAPPINGFILE)
    entries = {}

    # Common files
    for key, val in mapping.get("files", {}).items():
        entries[key] = val

    # Host files
    hostname, hostfolder, hostkey, _ = detect_host()
    for key, val in mapping.get("hosts", {}).get(hostkey, {}).items():
        entries[key] = val

    all_targets = list(entries.values())
    sourcinglines = [f'[[ -f "$HOME/{target}" ]] && source "$HOME/{target}"' for target in all_targets]
    path_line = '[[ ":$PATH:" != ":$HOME/.local/bin/common:" ]] && export PATH="$HOME/.local/bin/common:$PATH"'
    sourcinglines.insert(0, path_line)

    if DRY_RUN:
        print("\n".join(sourcinglines))
        return

    tmp_file = tempfile.NamedTemporaryFile(delete=False)
    if zshrc_file.exists():
        shutil.copy(zshrc_file, tmp_file.name)

    with open(zshrc_file, "w") as out:
        out.write("\n".join(sourcinglines) + "\n")
        with open(tmp_file.name) as orig:
            out.write(orig.read())
    os.remove(tmp_file.name)
    log(f"Updated sourcing lines in {zshrc_file}")

# --- Save state ---
def save_state():
    if DRY_RUN:
        log("Dry run: state file not updated")
    else:
        STATEFILE.write_text(generate_state())
        log(f"Saved current state to {STATEFILE}")

# --- Main ---
def main():
    parse_args()
    hostname, hostfolder, hostkey, zshrc_file = detect_host()

    if UPDATE:
        info("Updating mapping and config files unconditionally...")
        buildmappingfile()
        buildconfigfile()
        updatesourcinglines(zshrc_file)
        save_state()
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

    if checkshouldrun():
        info("Starting dotsync configuration...")
        buildmappingfile()
        buildconfigfile()
        updatesourcinglines(zshrc_file)
        save_state()
        info("✓ Configuration complete.")
        info(f"→ Mapping file: {MAPPINGFILE}")
        info(f"→ Config file: {CONFIGFILE}")
        info(f"→ Sourcing updated in: {zshrc_file}")
    else:
        info("No changes detected. Nothing to do.")

if __name__ == "__main__":
    main()
