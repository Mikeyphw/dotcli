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
DOTSYNC_DIR = DOTFILES_DIR / "dotsync"
MAPPING_FILE = DOTSYNC_DIR / ".dotsync.mappings.toml"
CONFIG_FILE = DOTSYNC_DIR / ".dotsyncrc.toml"
STATE_FILE = DOTSYNC_DIR / ".dotsync.state"
BACKUP_DIR = DOTSYNC_DIR / "dotsync" / "backups"
HOSTS = {
    "mike-550XDA": "pc",
    "termux": "termux",
    "chroot-env": "chroot"
}

VERBOSE = False
DRY_RUN = False
FORCE = False


def log(msg):
    if VERBOSE:
        print(f"\033[1;34m[DEBUG]\033[0m {msg}")


def info(msg):
    print(f"\033[1;32m[INFO]\033[0m {msg}")


def warn(msg):
    print(f"\033[1;33m[WARN]\033[0m {msg}")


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




def detect_host():
    hostname = os.environ.get("HOSTNAME") or os.uname().nodename.split(".")[0]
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
    if not BACKUP_DIR.exists() and not DRY_RUN:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        log(f"Created backup dir {BACKUP_DIR}")
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for file in [MAPPING_FILE, CONFIG_FILE]:
        if file.exists() and not DRY_RUN:
            shutil.move(file, BACKUP_DIR / f"{file.name}.bak.{timestamp}")
            log(f"Moved {file} → {BACKUP_DIR}")


def ensure_target_dirs():
    """Make sure all special target dirs exist in $HOME."""
    for path in [
        Path.home() / ".local/bin",
        Path.home() / ".local/bin/common",
        Path.home() / ".local/share/zinit/completions",
    ]:
        if not path.exists() and not DRY_RUN:
            path.mkdir(parents=True, exist_ok=True)
            log(f"Created target dir {path}")

def handle_special_mapping(entry, section_table):
    """
    Apply special mapping rules:
    - common/bin → .local/bin/common
    - host bins → .local/bin
    - completions → .local/share/zinit/completions
    Do NOT overwrite existing keys.
    """
    rel = entry.relative_to(DOTFILES_DIR).as_posix()

    # --- Do not overwrite existing key ---
    if rel in section_table:
        log(f"Skipping special mapping for {rel} (kept user value)")
        return True  # skip further handling

    # --- Common bin files → .local/bin/common ---
    if entry.is_file() and rel.startswith("common/bin/"):
        target = f".local/bin/common/{entry.name}"
        if not DRY_RUN and not os.access(entry, os.X_OK):
            entry.chmod(entry.stat().st_mode | 0o111)
            log(f"Made {entry} executable")
        section_table[rel] = tomlkit.string(target)
        log(f"Special-mapped common bin file: {rel} → {target}")
        return True

    # --- Host bin files → .local/bin ---
    if entry.is_file() and "/bin/" in rel:
        target = f".local/bin/{entry.name}"
        if not DRY_RUN and not os.access(entry, os.X_OK):
            entry.chmod(entry.stat().st_mode | 0o111)
            log(f"Made {entry} executable")
        section_table[rel] = tomlkit.string(target)
        log(f"Special-mapped host bin file: {rel} → {target}")
        return True

    # --- Completions ---
    if entry.is_file() and "/completions/" in rel:
        target = f".local/share/zinit/completions/{entry.name}"
        section_table[rel] = tomlkit.string(target)
        log(f"Special-mapped completion file: {rel} → {target}")
        return True

    return False

def build_mapping_file():
    ensure_target_dirs()
    mapped_dirs = set()

    # Load existing mapping or create new document
    if MAPPING_FILE.exists():
        doc = tomlkit.parse(MAPPING_FILE.read_text())
    else:
        doc = tomlkit.document()
        doc.add(tomlkit.comment("dotsync file mappings"))
        doc["common"] = tomlkit.table()
        doc["hosts"] = tomlkit.table()

    # Ensure tables exist
    if "common" not in doc:
        doc["common"] = tomlkit.table()
    if "hosts" not in doc:
        doc["hosts"] = tomlkit.table()

    def should_include(path):
        rel = path.relative_to(DOTFILES_DIR).as_posix()
        if "/sourcing/" in rel:
            return True
        if rel.endswith("/sourcing"):
            return False
        if rel.endswith("/bin") or "/bin/" in rel:
            return False
        if rel.endswith("/completions") or "/completions/" in rel:
            return False
        for parent in mapped_dirs:
            if rel.startswith(parent + "/") and "/sourcing/" not in rel:
                return False
        return True

    # --- Process common files ---
    existing_common_keys = set(str(k) for k in doc["common"].keys())
    log(f"Existing keys in common: {sorted(existing_common_keys)}")

    for entry in (DOTFILES_DIR / "common").rglob("*"):
        if not entry.exists():
            continue
        rel = entry.relative_to(DOTFILES_DIR).as_posix().rstrip('/')
        log(f"Checking common key: {rel}")

        # Skip existing keys
        if rel in existing_common_keys:
            log(f"Skipping existing mapping for {rel} (kept user value)")
            continue

        # Handle special mapping (will not overwrite existing keys)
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

    # --- Process host files ---
    for host, folder in HOSTS.items():
        host_key = host.replace("-", "_")
        if host_key not in doc["hosts"]:
            doc["hosts"][host_key] = tomlkit.table()
        host_table = doc["hosts"][host_key]

        existing_host_keys = set(str(k) for k in host_table.keys())
        log(f"Existing keys in host '{host_key}': {sorted(existing_host_keys)}")

        for entry in (DOTFILES_DIR / folder).rglob("*"):
            if not entry.exists():
                continue
            rel = entry.relative_to(DOTFILES_DIR).as_posix().rstrip('/')
            log(f"Checking host '{host_key}' key: {rel}")

            # Skip existing keys
            if rel in existing_host_keys:
                log(f"Skipping existing host mapping for {rel} (kept user value)")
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

    # Write the file
    if DRY_RUN:
        print(tomlkit.dumps(doc))
    else:
        MAPPING_FILE.write_text(tomlkit.dumps(doc))
        log(f"Mapping file written to {MAPPING_FILE}")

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

    def unique(seq):
        seen = set()
        return [x for x in seq if not (x in seen or seen.add(x))]

    all_targets = unique(config + exports + aliases + others)
    sourcing_lines = [
        f'[[ -f "$HOME/{target}" ]] && source "$HOME/{target}"'
        for target in all_targets
    ]

    # Ensure .local/bin/common is in PATH
    path_line = '[[ ":$PATH:" != *":$HOME/.local/bin/common:"* ]] && export PATH="$HOME/.local/bin/common:$PATH"'
    sourcing_lines.insert(0, path_line)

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

    if UPDATE:
        info("Updating mapping and config files unconditionally (without deleting existing files)...")
        # Load existing mapping first (inside build_mapping_file)
        # Then backup files
        #backup_files()
        build_mapping_file()
        build_config_file()
        update_sourcing_lines(zshrc_file)
        save_state()
        info("✓ Update complete.")
        info(f"→ Mapping file: {MAPPING_FILE}")
        info(f"→ Config file: {CONFIG_FILE}")
        info(f"→ Sourcing updated in: {zshrc_file}")
        return

    if FORCE:
        for file in [MAPPING_FILE, CONFIG_FILE, STATE_FILE]:
            if file.exists():
                file.unlink()
                log(f"Deleted {file}")

    if check_should_run():
        info("Starting dotsync configuration...")
        # Backup after loading existing mapping
        #backup_files()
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
