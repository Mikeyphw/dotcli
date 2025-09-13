#!/usr/bin/env python3

import os
import sys
import argparse
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
import tomlkit

HOME = os.environ["HOME"]
DOTFILES_DIR = Path(HOME) / ".dotfiles"
MAPPING_FILE = DOTFILES_DIR / ".dotsync.mappings.toml"
CONFIG_FILE = DOTFILES_DIR / ".dotsyncrc.toml"
STATE_FILE = DOTFILES_DIR / ".dotsync.state"

HOSTS = {
    "mike-550XDA": "pc",
    "termux": "termux",
    "chroot-env": "chroot"
}

VERBOSE = False
DRY_RUN = False
FORCE = False

def log(msg):
    if VERBOSE: print(f"\033[1;34m[DEBUG]\033[0m {msg}")

def info(msg):
    print(f"\033[1;32m[INFO]\033[0m {msg}")

def warn(msg):
    print(f"\033[1;33m[WARN]\033[0m {msg}")

def parse_args():
    global VERBOSE, DRY_RUN, FORCE
    parser = argparse.ArgumentParser()
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    VERBOSE = args.verbose
    DRY_RUN = args.dry_run
    FORCE = args.force

def detect_host():
    hostname = os.environ.get("HOSTNAME") or os.uname().nodename.split('.')[0]
    host_folder = HOSTS.get(hostname)
    if not host_folder:
        warn(f"Unrecognized hostname: {hostname}")
        sys.exit(1)
    host_key = hostname.replace("-", "_")
    zshrc_file = DOTFILES_DIR / host_folder / "zshrc.sh"
    log(f"Detected host: {hostname} → folder: {host_folder}")
    return hostname, host_folder, host_key, zshrc_file

def generate_state():
    lines = []
    for folder in ["common"] + list(HOSTS.values()):
        for path in (DOTFILES_DIR / folder).rglob("*"):
            if path.is_file():
                try:
                    mtime = int(path.stat().st_mtime)
                    lines.append(f"{path} {mtime}")
                except FileNotFoundError:
                    continue
    return "\n".join(sorted(lines))

def check_should_run():
    if FORCE:
        log("Force flag set — will run")
        return True
    if not all(f.exists() for f in [MAPPING_FILE, CONFIG_FILE, STATE_FILE]):
        log("Missing mapping/config/state file — will run")
        return True
    tmp_state = generate_state()
    current_state = STATE_FILE.read_text()
    if tmp_state != current_state:
        log("Detected changes — will run")
        return True
    log("No changes detected — skipping")
    return False

def backup_files():
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for file in [MAPPING_FILE, CONFIG_FILE]:
        if file.exists() and not DRY_RUN:
            shutil.copy(file, f"{file}.bak.{timestamp}")
            log(f"Backed up {file}")

def build_mapping_file():
    existing = set()
    mapped_dirs = set()

    if MAPPING_FILE.exists():
        doc = tomlkit.parse(MAPPING_FILE.read_text())
        existing.update((doc.get("common") or {}).keys())
        for host_data in (doc.get("hosts") or {}).values():
            existing.update((host_data or {}).keys())

    def is_mapped(key): return key in existing

    def should_include(path):
        rel = path.relative_to(DOTFILES_DIR).as_posix()
        # Always include sourcing contents
        if "/sourcing/" in rel:
            return True
        # Exclude sourcing folder itself
        if rel.endswith("/sourcing"):
            return False
        # Exclude bin/ and completions/ folders (special handling later)
        if rel.endswith("/bin") or "/bin/" in rel:
            return False
        if rel.endswith("/completions") or "/completions/" in rel:
            return False
        # Skip if inside a mapped folder (unless sourcing)
        for parent in mapped_dirs:
            if rel.startswith(parent + "/") and "/sourcing/" not in rel:
                return False
        return True

    def handle_special_mapping(entry, section_table, prefix=""):
        rel = entry.relative_to(DOTFILES_DIR).as_posix()
        if "/bin/" in rel or rel.endswith("/bin"):
            target = f".local/bin/{entry.name}"
            if not DRY_RUN and entry.is_file() and os.access(entry, os.X_OK) is False:
                entry.chmod(entry.stat().st_mode | 0o111)
                log(f"Made {entry} executable")
            section_table[rel] = tomlkit.string(target)
            log(f"Special-mapped bin file: {rel} → {target}")
            return True
        elif "/completions/" in rel or rel.endswith("/completions"):
            target = f".local/share/zinit/completions/{entry.name}"
            section_table[rel] = tomlkit.string(target)
            log(f"Special-mapped completion file: {rel} → {target}")
            return True
        return False

    doc = tomlkit.document()
    doc.add(tomlkit.comment("dotsync file mappings"))
    doc["common"] = tomlkit.table()

    # Common folder
    for entry in (DOTFILES_DIR / "common").rglob("*"):
        if not entry.exists():
            continue
        rel = entry.relative_to(DOTFILES_DIR).as_posix()
        if is_mapped(rel):
            continue
        # Handle bin/completions specially
        if handle_special_mapping(entry, doc["common"]):
            continue
        if not should_include(entry):
            continue
        value = tomlkit.string(f".common-env/{entry.name}")
        if entry.is_dir():
            value.comment("folder")
            mapped_dirs.add(rel)
        doc["common"][rel] = value
        log(f"Mapped {'folder' if entry.is_dir() else 'file'}: {rel}")

    # Host-specific folders
    hosts_table = tomlkit.table()
    for host, folder in HOSTS.items():
        host_key = host.replace("-", "_")
        host_table = tomlkit.table()
        for entry in (DOTFILES_DIR / folder).rglob("*"):
            if not entry.exists():
                continue
            rel = entry.relative_to(DOTFILES_DIR).as_posix()
            if is_mapped(rel):
                continue
            if handle_special_mapping(entry, host_table):
                continue
            if not should_include(entry):
                continue
            value = tomlkit.string(entry.name)
            if entry.is_dir():
                value.comment("folder")
                mapped_dirs.add(rel)
            host_table[rel] = value
            log(f"Mapped {'folder' if entry.is_dir() else 'file'}: {rel}")
        hosts_table[host_key] = host_table

    doc["hosts"] = hosts_table

    if DRY_RUN:
        print(tomlkit.dumps(doc))
    else:
        MAPPING_FILE.write_text(tomlkit.dumps(doc))
def build_config_file():
    doc = tomlkit.document()
    doc.add(tomlkit.comment("dotsync configuration file"))
    doc["dotfiles_dir"] = ".dotfiles"
    doc["files"] = tomlkit.table()

    mapping = tomlkit.parse(MAPPING_FILE.read_text())
    for key, val in (mapping.get("common") or {}).items():
        value = tomlkit.string(val)
        path = DOTFILES_DIR / key
        if path.is_dir():
            value.comment("folder")
        doc["files"][key] = value

    hosts_table = tomlkit.table()
    for host_key, host_data in (mapping.get("hosts") or {}).items():
        host_table = tomlkit.table()
        host_table["git"] = "ANY"
        files_table = tomlkit.table()
        for key, val in (host_data or {}).items():
            value = tomlkit.string(val)
            path = DOTFILES_DIR / key
            if path.is_dir():
                value.comment("folder")
            files_table[key] = value
        host_table["files"] = files_table
        hosts_table[host_key] = host_table
    doc["hosts"] = hosts_table

    if DRY_RUN:
        print(tomlkit.dumps(doc))
    else:
        CONFIG_FILE.write_text(tomlkit.dumps(doc))

def update_sourcing_lines(zshrc_file):
    mapping = tomlkit.parse(MAPPING_FILE.read_text())
    entries = {}
    for section in [mapping.get("common")] + list((mapping.get("hosts") or {}).values()):
        if isinstance(section, dict):
            for key, val in section.items():
                if "/sourcing/" in key and isinstance(val, str):
                    entries[key] = val

    # Categorize sourcing targets
    config, exports, aliases, others = [], [], [], []
    for source, target in entries.items():
        if source == "common/sourcing/config.sh":
            config.append(target)
        elif "export" in source:
            exports.append(target)
        elif "alias" in source:
            aliases.append(target)
        else:
            others.append(target)

    # Deduplicate while preserving order
    def unique(seq):
        seen = set()
        return [x for x in seq if not (x in seen or seen.add(x))]

    all_targets = unique(config + exports + aliases + others)
    sourcing_lines = [f'[[ -f "$HOME/{target}" ]] && source "$HOME/{target}"' for target in all_targets]

    if DRY_RUN:
        print("\n".join(sourcing_lines))
        return

    tmp_file = tempfile.NamedTemporaryFile(delete=False)
    if zshrc_file.exists():
        shutil.copy(zshrc_file, tmp_file.name)

    with open(zshrc_file, "w") as out:
        out.write("\n".join(sourcing_lines) + "\n")
        with open(tmp_file.name) as orig:
            out.write(orig.read())
    os.remove(tmp_file.name)
    log(f"Updated sourcing lines in {zshrc_file}")

def save_state():
    if DRY_RUN:
        log("Dry run: state file not updated")
    else:
        STATE_FILE.write_text(generate_state())
        log(f"Saved current state to {STATE_FILE}")

def main():
    parse_args()
    hostname, host_folder, host_key, zshrc_file = detect_host()

    if FORCE:
        for file in [MAPPING_FILE, CONFIG_FILE, STATE_FILE]:
            if file.exists():
                file.unlink()
                log(f"Deleted {file}")

    if check_should_run():
        info("Starting dotsync configuration...")
        backup_files()
        build_mapping_file()
        build_config_file()
        update_sourcing_lines(zshrc_file)
        save_state()
        info("✓ Configuration complete.")
        info(f"→ Mapping file: {MAPPING_FILE}")
        info(f"→ Config file: {CONFIG_FILE}")
        info(f"→ Sourcing updated in: {zshrc_file}")
    else:
        info("No changes detected. Nothing to do.")

if __name__ == "__main__":
    main()
