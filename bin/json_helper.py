#!/usr/bin/env python3
"""
json_helper.py - Helper for dotsync
Respects ARCH_HOME for chroot environments.
"""

import os
import sys
import json
import shutil
import subprocess
from pathlib import Path

# --- Globals ---
REAL_HOME = Path(os.environ.get("ARCH_HOME", str(Path.home())))


# --- Helpers ---
def load_json(config_path: str) -> dict:
    with open(config_path, "r") as f:
        return json.load(f)


def normalize_host(host: str) -> str:
    return host.replace(".", "_").replace("-", "_").lower()


def get_value(key: str, config_path: str) -> str:
    cfg = load_json(config_path)
    return str(cfg.get(key, ""))


def get_json(key: str, config_path: str) -> str:
    cfg = load_json(config_path)
    parts = key.split(".")
    val = cfg
    for p in parts:
        if isinstance(val, dict) and p in val:
            val = val[p]
        else:
            return ""
    return json.dumps(val)


def get_host_ip_port(host: str, config_path: str) -> str:
    cfg = load_json(config_path)
    norm = normalize_host(host)
    entry = cfg.get("hosts", {}).get(norm, {})
    ip = entry.get("ip", "")
    port = entry.get("port", "22")
    return f"{ip}:{port}" if ip else ""


def get_host_field(host: str, field: str, config_path: str) -> str:
    cfg = load_json(config_path)
    norm = normalize_host(host)
    entry = cfg.get("hosts", {}).get(norm, {})
    return str(entry.get(field, ""))


def get_hosts_list(host_type: str, current_host: str, config_path: str) -> str:
    cfg = load_json(config_path)
    hosts = []
    for name, entry in cfg.get("hosts", {}).items():
        if host_type and not entry.get("git", False):
            continue
        hosts.append(name)
    return "\n".join(hosts)


def get_files_lines(host: str, config_path: str) -> str:
    cfg = load_json(config_path)
    norm = normalize_host(host)
    files = cfg.get("files", {}).get(norm, [])
    return "\n".join(files)


def extract_mapping(mapping_file: str, host: str) -> str:
    with open(mapping_file, "r") as f:
        cfg = json.load(f)
    norm = normalize_host(host)
    mappings = cfg.get(norm, [])
    return "\n".join(f"{m['src']}:{m['dst']}" for m in mappings)


def symlink_dotfiles(config_path: str, hostname: str, dotfiles_dir: str, backup_dir: str, record_file: str, verbose: bool = False):
    cfg = load_json(config_path)
    norm = normalize_host(hostname)
    mappings = cfg.get("files", {}).get(norm, [])

    record_lines = []
    for entry in mappings:
        src, dst = entry.split(":", 1)
        src_path = Path(dotfiles_dir) / src
        dst_path = REAL_HOME / dst

        if not src_path.exists():
            continue

        dst_path.parent.mkdir(parents=True, exist_ok=True)

        if dst_path.is_symlink() or dst_path.exists():
            backup_path = Path(backup_dir) / dst
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dst_path), str(backup_path))

        # Use sudo ln -s for chroot compatibility
        try:
            subprocess.run(
                ["sudo", "ln", "-sf", str(src_path), str(dst_path)],
                check=True,
            )
            if verbose:
                print(f"Linked {dst_path} -> {src_path}")
            record_lines.append(str(dst_path))
        except subprocess.CalledProcessError as e:
            print(f"Failed to link {dst_path}: {e}", file=sys.stderr)

    with open(record_file, "w") as f:
        f.write("\n".join(record_lines))


def copy_local_to_repo(mapping_file: str, host: str, local_home: str, repo_dir: str, verbose: bool = False):
    with open(mapping_file, "r") as f:
        cfg = json.load(f)
    norm = normalize_host(host)
    mappings = cfg.get(norm, [])
    for m in mappings:
        src = REAL_HOME / m["dst"]
        dst = Path(repo_dir) / m["src"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.exists():
            shutil.copy2(src, dst)
            if verbose:
                print(f"Copied {src} -> {dst}")


def copy_repo_to_local(mapping_file: str, host: str, repo_dir: str, local_home: str, verbose: bool = False):
    with open(mapping_file, "r") as f:
        cfg = json.load(f)
    norm = normalize_host(host)
    mappings = cfg.get(norm, [])
    for m in mappings:
        src = Path(repo_dir) / m["src"]
        dst = REAL_HOME / m["dst"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.exists():
            shutil.copy2(src, dst)
            if verbose:
                print(f"Copied {src} -> {dst}")


# --- CLI ---
if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(1)
    cmd = sys.argv[1]
    args = sys.argv[2:]

    if cmd == "get_value":
        print(get_value(*args))
    elif cmd == "get_json":
        print(get_json(*args))
    elif cmd == "normalize_host":
        print(normalize_host(*args))
    elif cmd == "get_host_ip_port":
        print(get_host_ip_port(*args))
    elif cmd == "get_host_field":
        print(get_host_field(*args))
    elif cmd == "get_hosts_list":
        print(get_hosts_list(*args))
    elif cmd == "get_files_lines":
        print(get_files_lines(*args))
    elif cmd == "extract_mapping":
        print(extract_mapping(*args))
    elif cmd == "symlink_dotfiles":
        symlink_dotfiles(*args)
    elif cmd == "copy_local_to_repo":
        copy_local_to_repo(*args)
    elif cmd == "copy_repo_to_local":
        copy_repo_to_local(*args)
    else:
        sys.exit(1)
        
