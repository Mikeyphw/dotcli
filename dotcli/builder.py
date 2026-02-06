#!/usr/bin/env python3
"""
Dotfile Build System

A command-line tool for managing dotfiles with host-specific configurations,
special mapping rules, and automatic sourcing.sh generation.
"""

import argparse
import fnmatch
import json
import json5
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from .paths import (
    DOTFILES_DIR,
    HOME_DIR,
    COMMON_ENV_DIR,
    COMPLETIONS_COMMON_DIR,
    COMPLETIONS_SPECIFIC_DIR,
    state_file,
    config_file,
    common_dir,
    host_dir,
    hosts_json,
    sourcing_dir,
    sourcing_file,
    backup_dir,
    zsh_config,
)
from rich.console import Console
from typing import Dict, Any, Optional, cast


def get_host():
    """Determine and normalize the host using $HOSTNAME."""
    hostname = os.environ.get("HOSTNAME", "unknown")
    normalized = hostname.replace(".", "_").replace("-", "_")
    return normalized


def get_hosts():
    """Get list of hosts from hosts.json, fallback to current host."""
    hosts_json_path = hosts_json()
    if hosts_json_path.exists():
        try:
            with open(hosts_json_path, "r") as f:
                data = json5.load(f)
                enabled_hosts = [host for host, metadata in data.items() if metadata.get("enabled", True)]
                return enabled_hosts
        except json.JSONDecodeError:
            pass
    return [get_host()]


def load_ignore_patterns(dotfiles_dir: Path, host: str) -> tuple[list[str], list[str]]:
    """Load ignore patterns from .dotignore.json file at the root of $DOTFILES.
    
    Returns:
        tuple: (mapping_patterns, sourcing_patterns)
    """
    ignore_file = dotfiles_dir / ".dotignore.json"
    mapping_patterns = []
    sourcing_patterns = []
    if ignore_file.exists():
        try:
            with open(ignore_file, "r") as f:
                data = json5.load(f)
            # Get common patterns
            common = data.get("common", {})
            mapping_patterns.extend(common.get("mapping", []))
            sourcing_patterns.extend(common.get("sourcing", []))
            # Get host-specific patterns
            host_data = data.get("hosts", {}).get(host, {})
            mapping_patterns.extend(host_data.get("mapping", []))
            sourcing_patterns.extend(host_data.get("sourcing", []))
        except json.JSONDecodeError:
            pass
    return mapping_patterns, sourcing_patterns





def should_ignore(rel_path: str, ignore_patterns: list[str]) -> bool:
    """Check if a relative path matches any ignore pattern."""
    for pattern in ignore_patterns:
        if fnmatch.fnmatch(rel_path, pattern):
            return True
        # Also check if any parent directory matches
        parts = Path(rel_path).parts
        for i in range(len(parts)):
            parent_path = "/".join(parts[:i+1])
            if fnmatch.fnmatch(parent_path, pattern):
                return True
        # Check if the pattern matches any subdirectory recursively
        if pattern.endswith("/*"):
            base_pattern = pattern[:-2]
            if rel_path.startswith(base_pattern + "/"):
                return True
    return False


def should_build_for_hosts(args, dotfiles_dir, hosts, state_file):
    """Check if build should run based on conditions for any host."""
    if args.update:
        return True

    # Check if required files are missing
    config_file_path = config_file()
    if (
        not config_file_path.exists()
        or not state_file.exists()
    ):
        return True

    # Check timestamps
    if not state_file.exists():
        return True

    try:
        with open(state_file, "r") as f:
            state = json5.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return True

    # Check common directory
    common_dir_path = common_dir()
    if common_dir_path.exists():
        common_mtime = state.get("common", 0)
        current_mtime = get_dir_mtime(common_dir_path)
        if current_mtime > common_mtime:
            return True

    # Check host-specific directories for any host
    for host in hosts:
        host_dir_path = host_dir(host)
        if host_dir_path.exists():
            host_mtime = state.get(host, 0)
            current_mtime = get_dir_mtime(host_dir_path)
            if current_mtime > host_mtime:
                return True

    return False


def get_dir_mtime(directory):
    """Get the latest modification time for a directory recursively."""
    if not directory.exists():
        return 0
    return max(
        (f.stat().st_mtime for f in directory.rglob("*") if f.is_file()), default=0
    )
def scan_directory(path: Path, rel_path: Path, scope_name: str, dest_dict: Dict[str, Dict[str, Any]], ignore_patterns: list[str]) -> None:
    """
    Directory mapping rules:
    - If directory has .symlink_content → map *files in immediate subdirectory only, NO recursion*
    - If directory does NOT → map the directory itself only, NO recursion
    - Special: Skip certain directories like 'sourcing' that are handled specially
    """
    # Special: Skip 'sourcing' directories as they are handled specially
    if rel_path.name == "sourcing":
        return

    # Special: Handle 'home_sourcing' directories - map files recursively
    if rel_path.name == "home_sourcing":
        for fp in path.rglob("*"):
            if fp.is_file():
                inner_rel = fp.relative_to(path.parent)
                filename_no_ext = fp.stem
                target = f".{filename_no_ext}"
                entry = {"target": target, "type": "file"}
                if scope_name == "common":
                    entry["ignore_hosts"] = []
                dest_dict[str(inner_rel)] = entry
        return  # Do not map the directory itself

    marker = path / ".symlink_content"

    # Case 1: folder has .symlink_content
    if marker.exists():
        for item in path.iterdir():
            if item.name == ".symlink_content":
                continue
            inner_rel = rel_path / item.name
            rel_str = str(inner_rel)
            if should_ignore(rel_str, ignore_patterns):
                continue
            if item.is_file():
                target = apply_mapping_rules(inner_rel, scope_name, is_file=True)
                dest_dict[str(inner_rel)] = {"target": target, "type": "file"}
            elif item.is_dir():
                target = apply_mapping_rules(inner_rel, scope_name, is_file=False)
                dest_dict[str(inner_rel)] = {"target": target, "type": "dir"}
        return

    # Case 2: folder does NOT have .symlink_content → map directory ONLY
    target = apply_mapping_rules(rel_path, scope_name, is_file=False)
    if target is not None or (target is None and str(rel_path) not in ["sourcing", "bin", "completions", "home_sourcing"]):
        entry = {"target": target, "type": "dir"}
        if scope_name == "common":
            entry["ignore_hosts"] = []
        dest_dict[str(rel_path)] = entry

    # DO NOT recurse
    return
def scan_file(path: Path, rel_path: Path, scope_name: str, dest_dict: Dict[str, Dict[str, Any]]) -> None:
    """File mapping rules."""
    parts = rel_path.parts

    # Skip sourcing files unless mapping rules apply
    if "sourcing" in parts:
        return

    # Skip because handled by directory logic
    if (path.parent / ".symlink_content").exists():
        return

    # Handle home_sourcing special case
    if "home_sourcing" in parts:
        filename_no_ext = path.stem
        target = f".{filename_no_ext}"
    else:
        target = apply_mapping_rules(rel_path, scope_name, is_file=True)

    if target is not None:
        entry = {"target": target, "type": "file"}
        if scope_name == "common":
            entry["ignore_hosts"] = []
        dest_dict[str(rel_path)] = entry

def scan_files(dotfiles_dir, host) -> Dict[str, Any]:
    """Scan directories and return structured mappings."""
    mappings: Dict[str, Any] = {"common": {}, "hosts": {host: {}}}
    mapping_patterns, _ = load_ignore_patterns(dotfiles_dir, host)

    def scan_scope(scope_dir, scope_name, dest_dict: Dict[str, Dict[str, Any]]):
        if not scope_dir.exists():
            return

        # Only iterate the *top-level entries* in this scope
        for path in scope_dir.iterdir():
            rel = path.relative_to(scope_dir)
            rel_str = str(rel)

            # Skip if matches ignore patterns
            if should_ignore(rel_str, mapping_patterns):
                continue

            if path.is_dir():
                scan_directory(path, rel, scope_name, dest_dict, mapping_patterns)
            else:
                scan_file(path, rel, scope_name, dest_dict)

    scan_scope(common_dir(), "common", mappings["common"])
    scan_scope(host_dir(host), host, mappings["hosts"][host])

    return mappings

def apply_mapping_rules(rel_path: Path, scope: str, is_file: bool = True) -> Optional[str]:
    """Apply special mapping rules to determine target path under $HOME."""
    parts = list(rel_path.parts)
    filename = rel_path.name

    # Rule for home_sourcing
    if "home_sourcing" in parts[:-1]:
        stem = Path(filename).stem
        target = f".{stem}"
        return str(target)

    # Rule A: Directories named "sourcing" - ignore directories, only map files
    if "sourcing" in parts[:-1]:  # if sourcing is in parent directories
        if scope == "common":
            target = Path(COMMON_ENV_DIR) / filename
        else:
            target = Path(filename)
        return str(target)

    # Rule B: Directories named "bin"
    if "bin" in parts[:-1]:
        target = Path(".local/bin") / ("common" if scope == "common" else "specific") / filename
        return str(target)

    # Rule C: Directories named "completions"
    if "completions" in parts[:-1]:
        target = Path(".completions") / ("common" if scope == "common" else "specific") / filename
        return str(target)

    # Rule D: Files inside bin/
    if is_file and len(parts) > 1 and parts[0] == "bin":
        target = Path(".local/bin") / ("common" if scope == "common" else "specific") / filename
        return str(target)

    # Rule E: Files inside completions/
    if is_file and len(parts) > 1 and parts[0] == "completions":
        target = Path(".completions") / ("common" if scope == "common" else "specific") / filename
        return str(target)

    # Rule F: Files inside sourcing/
    if is_file and len(parts) > 1 and parts[0] == "sourcing":
        if scope == "common":
            target = Path(COMMON_ENV_DIR) / filename
        else:
            target = Path(filename)
        return str(target)

    # Special rule for bin directory itself
    if not is_file and str(rel_path) == "bin":
        if scope == "common":
            return ".local/bin/common"
        else:
            return ".local/bin/specific"

    # Special rule for completions directory itself
    if not is_file and str(rel_path) == "completions":
        if scope == "common":
            return COMPLETIONS_COMMON_DIR
        else:
            return COMPLETIONS_SPECIFIC_DIR


    # Special: Skip mapping certain directories that are handled specially
    if not is_file and str(rel_path) in ["sourcing", "bin", "completions", "home_sourcing"]:
        return None

    # Rule G: Default rule - None for both files and directories not covered by specific rules
    return None


def deep_merge(dict1: Dict[str, Any], dict2: Dict[str, Any]) -> Dict[str, Any]:
    """Perform deep merge of two dictionaries without overwriting existing keys."""
    result = dict1.copy()
    for key, value in dict2.items():
        if key not in result:
            result[key] = value
        elif isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        # Do not overwrite existing non-dict values
    return result

def normalize_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Convert old config format to new dict format for common entries."""
    if "common" in config:
        common_config = config["common"]
        if isinstance(common_config, dict):
            for key, value in list(common_config.items()):
                if isinstance(value, str):
                    # Convert old format to new dict format
                    common_config[key] = {"target": value, "ignore_hosts": [], "type": "file" if "." in key else "dir"}
                elif not isinstance(value, dict):
                    # Remove invalid entries that are not str or dict
                    del common_config[key]
    return config

def dump_json_with_comments(data, file, indent=2):
    """
    Dump JSON with comments indicating type for mappings.
    Ensures commas are placed BEFORE comments.
    Example:
        "bin": ".local/bin/common", // dir
    """

    def write_value(val, level):
        if val is None:
            file.write("null")
        elif isinstance(val, str):
            file.write(f'"{val}"')
        elif isinstance(val, bool):
            file.write("true" if val else "false")
        elif isinstance(val, (int, float)):
            file.write(str(val))
        elif isinstance(val, dict):
            write_object(val, level)
        elif isinstance(val, list):
            write_list(val, level)
        else:
            raise TypeError(f"Unsupported type: {type(val)}")

    def write_object(obj, level):
        indent_str = " " * (level * indent)
        file.write("{\n")

        items = list(obj.items())
        for i, (key, value) in enumerate(items):
            is_last = (i == len(items) - 1)

            file.write(indent_str + " " * indent)
            file.write(f'"{key}": ')

            if isinstance(value, dict) and "type" in value and "target" in value:
                # write the full dict
                write_value(value, level + 1)
                if not is_last:
                    file.write(",")
                file.write("\n")
            else:
                write_value(value, level + 1)
                if not is_last:
                    file.write(",")
                file.write("\n")

        file.write(indent_str + "}")

    def write_list(lst, level):
        indent_str = " " * (level * indent)
        file.write("[\n")

        for i, item in enumerate(lst):
            is_last = (i == len(lst) - 1)
            file.write(indent_str + " " * indent)
            write_value(item, level + 1)
            if not is_last:
                file.write(",")
            file.write("\n")

        file.write(indent_str + "]")

    write_value(data, 0)
    file.write("\n")



def generate_dotsyncrc(dotfiles_dir, mappings: Dict[str, Any], host: str) -> Dict[str, Any]:
    """Generate dotsyncrc.json config file."""
    config: Dict[str, Any] = {"common": mappings.get("common", {}), "hosts": {}}

    # Load metadata from hosts.json if exists
    hosts_json_path = hosts_json()
    metadata: Dict[str, Any] = {}
    if hosts_json_path.exists():
        try:
            with open(hosts_json_path, "r") as f:
                all_metadata = json5.load(f)
                metadata = all_metadata.get(host, {})
        except json.JSONDecodeError:
            pass

    host_files = mappings.get("hosts", {}).get(host, {})
    config["hosts"][host] = {**metadata, "files": host_files}

    # Override host-specific home_sourcing with common's
    for key, value in config["common"].items():
        if value.get("target", "").startswith(".") and value.get("type") == "file":
            config["hosts"][host]["files"][key] = value

    return config


def generate_sourcing_sh(dotfiles_dir, host, files, dry_run=False):
    """Generate .dotfiles/<host>/sourcing.sh"""
    sourcing_dir_path = sourcing_dir(host)
    sourcing_file_path = sourcing_file(sourcing_dir_path)

    if not dry_run:
        sourcing_dir_path.mkdir(parents=True, exist_ok=True)

    # Load sourcing ignore patterns
    _, sourcing_patterns = load_ignore_patterns(dotfiles_dir, host)

    # Collect sourcing files
    sourcing_files = []
    # Collect from common/sourcing
    common_sourcing_dir = dotfiles_dir / "common" / "sourcing"
    if common_sourcing_dir.exists():
        for f in common_sourcing_dir.iterdir():
            if f.is_file() and f.name != "zsh_plugins.zsh":
                rel_path = f"common/sourcing/{f.name}"
                if not should_ignore(rel_path, sourcing_patterns):
                    sourcing_files.append((str(f), rel_path))
    # Collect from common/home_sourcing
    common_home_sourcing_dir = dotfiles_dir / "common" / "home_sourcing"
    if common_home_sourcing_dir.exists():
        for f in common_home_sourcing_dir.iterdir():
            if f.is_file() and f.name != "zsh_plugins.zsh":
                rel_path = f"common/home_sourcing/{f.name}"
                if not should_ignore(rel_path, sourcing_patterns):
                    sourcing_files.append((str(f), rel_path))
    # Collect from host/sourcing
    host_sourcing_dir = dotfiles_dir / host / "sourcing"
    if host_sourcing_dir.exists():
        for f in host_sourcing_dir.iterdir():
            if f.is_file() and f.name != "zsh_plugins.zsh":
                rel_path = f"{host}/sourcing/{f.name}"
                if not should_ignore(rel_path, sourcing_patterns):
                    sourcing_files.append((str(f), rel_path))
    # Collect from host/home_sourcing
    host_home_sourcing_dir = dotfiles_dir / host / "home_sourcing"
    if host_home_sourcing_dir.exists():
        for f in host_home_sourcing_dir.iterdir():
            if f.is_file() and f.name != "zsh_plugins.zsh":
                rel_path = f"{host}/home_sourcing/{f.name}"
                if not should_ignore(rel_path, sourcing_patterns):
                    sourcing_files.append((str(f), rel_path))

    # Check for zsh-config.sh in common
    zsh_config_path = zsh_config()
    if zsh_config_path.exists() and zsh_config_path.name != "zsh_plugins.zsh":
        rel_path = "common/zsh-config.sh"
        if not should_ignore(rel_path, sourcing_patterns):
            sourcing_files.insert(0, (str(zsh_config_path), rel_path))

    # Sort sourcing files: common first, then host with "exports" in name, then others
    if sourcing_files:
        def sort_key(item):
            path, rel = item
            if rel.startswith("common/"):
                return 0
            elif "exports" in rel:
                return 1
            else:
                return 2

        sourcing_files.sort(key=sort_key)

    # Generate content
    content = "#!/bin/bash\n\n"
    content += "# Prepend PATH\n"
    content += 'export PATH="$HOME/.local/bin/common:$HOME/.local/bin/specific:$PATH"\n\n'

    content += "# Add completions to fpath\n"
    content += 'fpath=($HOME/.completions/common $HOME/.completions/specific $fpath)\n\n'

    content += "# Source files\n"
    for path, rel in sourcing_files:
        content += f'source "$DOTFILES/{rel}"\n'

    if dry_run:
        print(f"Would create {sourcing_file_path} with content:")
        print(content)
    else:
        with open(sourcing_file_path, "w") as f:
            f.write(content)
        sourcing_file_path.chmod(0o755)

    return sourcing_file_path


def save_state(dotfiles_dir, host, state_file_path, dry_run=False):
    """Save timestamp state."""
    state = {}

    common_dir_path = common_dir()
    if common_dir_path.exists():
        state["common"] = get_dir_mtime(common_dir_path)

    host_dir_path = host_dir(host)
    if host_dir_path.exists():
        state[host] = get_dir_mtime(host_dir_path)

    if not dry_run:
        with open(state_file_path, "w") as f:
            json.dump(state, f, indent=2)


def load_state(state_file):
    """Load timestamp state."""
    if not state_file.exists():
        return {}
    try:
        with open(state_file, "r") as f:
            return json5.load(f)
    except json.JSONDecodeError:
        return {}


def backup_files(dotfiles_dir, dry_run=False):
    """Backup old config files with timestamp."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir_path = backup_dir(timestamp)

    files_to_backup = []

    if files_to_backup:
        if dry_run:
            print(f"Would create backup directory {backup_dir_path}")
            for f in files_to_backup:
                print(f"Would backup {f} to {backup_dir_path / f.name}")
        else:
            backup_dir_path.mkdir(parents=True, exist_ok=True)
            for f in files_to_backup:
                shutil.copy2(f, backup_dir_path / f.name)


def build_main(args):
    console = Console(quiet=args.quiet)

    # Handle build run command
    if args.build_command == "run":
        # Get environment variables
        dotfiles_dir = DOTFILES_DIR
        home_dir = HOME_DIR

        hosts = get_hosts()
        current_host = get_host()
        if args.verbose:
            print(f"Hosts: {hosts}")
            print(f"Current host: {current_host}")
            print(f"Dotfiles dir: {dotfiles_dir}")

        state_file_path = state_file()

        # Check if build is needed (skip for dry-run to always show output)
        if not args.dry_run and not should_build_for_hosts(args, dotfiles_dir, hosts, state_file_path) and not args.update:
            print("Build skipped: No changes detected")
            return

        if args.verbose:
            print("Building dotfiles...")

        try:
            # Backup old files
            if not args.dry_run:
                backup_files(dotfiles_dir, args.dry_run)

            # Scan files for all hosts and accumulate mappings
            all_scanned_mappings = {"common": {}, "hosts": {}}
            for host in hosts:
                scanned_mappings = scan_files(dotfiles_dir, host)
                all_scanned_mappings = deep_merge(all_scanned_mappings, scanned_mappings)

            if args.verbose:
                total_files = len(all_scanned_mappings.get("common", {})) + sum(
                    len(host_files) for host_files in all_scanned_mappings.get("hosts", {}).values()
                )
                print(f"Scanned {total_files} files")

            # Generate config.json
            config_file_path = config_file()
            existing_config = {}
            if config_file_path.exists():
                try:
                    with open(config_file_path, "r") as f:
                        existing_config = json5.load(f)
                except Exception:
                    pass

            # Normalize existing config to new format
            existing_config = normalize_config(existing_config)

            new_config = deep_merge(existing_config, all_scanned_mappings)

            if args.dry_run:
                print(f"Would write config to {config_file_path}")
                dump_json_with_comments(new_config, sys.stdout)
            else:
                config_file_path.parent.mkdir(parents=True, exist_ok=True)
                with open(config_file_path, "w") as f:
                    dump_json_with_comments(new_config, f)

            # Generate sourcing.sh for each host (only current host in dry-run)
            hosts_to_process = [current_host] if args.dry_run else hosts
            for host in hosts_to_process:
                flat_files = {}
                flat_files.update(all_scanned_mappings.get("common", {}))
                flat_files.update(all_scanned_mappings.get("hosts", {}).get(host, {}))
                generate_sourcing_sh(dotfiles_dir, host, flat_files, args.dry_run)

            # Save state for all hosts
            state = {}
            common_dir_path = common_dir()
            if common_dir_path.exists():
                state["common"] = get_dir_mtime(common_dir_path)
            for host in hosts:
                host_dir_path = host_dir(host)
                if host_dir_path.exists():
                    state[host] = get_dir_mtime(host_dir_path)

            if not args.dry_run:
                with open(state_file_path, "w") as f:
                    json.dump(state, f, indent=2)

            print("Build complete")
            if not args.dry_run:
                config_file_path = config_file()
                if config_file_path.exists():
                    subprocess.run(["bat", str(config_file_path)])
        except Exception as e:
            print(f"Build failed: {e}")
            sys.exit(1)
        return

    

    # Handle different commands
