#!/usr/bin/env python3
import os
import sys
import shutil
import json
import subprocess
from pathlib import Path
from datetime import datetime

# ==========================================================
# Loaders
# ==========================================================

def load_config(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def load_hosts_json():
    """Load hosts.json from the same directory as this script."""
    script_dir = Path(__file__).resolve().parent
    hosts_path = script_dir / "hosts.json"
    if not hosts_path.exists():
        print(f"Error: hosts.json not found at {hosts_path}", file=sys.stderr)
        sys.exit(1)
    try:
        with open(hosts_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        print(f"Error parsing {hosts_path}: {e}", file=sys.stderr)
        sys.exit(1)

# ==========================================================
# Helpers
# ==========================================================

def normalize_host(hostname):
    """Normalize hostname: replace '.' and '-' with '_'"""
    return hostname.replace(".", "_").replace("-", "_")

def get_current_hostname():
    """Return normalized hostname strictly from $HOSTNAME env var."""
    hostname = os.environ.get("HOSTNAME")
    if not hostname:
        print("Error: $HOSTNAME not set in environment.", file=sys.stderr)
        sys.exit(1)
    return normalize_host(hostname)

# ==========================================================
# Host-related utilities
# ==========================================================

def get_host_field(host, field, config_file=None):
    """Get specific field for a host from hosts.json"""
    hosts = load_hosts_json()
    host_key = normalize_host(host)
    if host_key in hosts:
        val = hosts[host_key].get(field)
        if val is None and field == "port":
            val = 22
        print(val if val is not None else "")
    else:
        print("")

def get_host_ip_port(hostname, config_file=None):
    """Return host ip and port in a -p <port> <ip> format."""
    hosts = load_hosts_json()
    host = normalize_host(hostname)
    if host in hosts:
        h = hosts[host]
        ip = h.get("ip", host)
        port = h.get("port", "")
        print(f"-p {port} {ip}" if port else ip)
    else:
        print(host)

def get_hosts_list(host_type, current_hostname, config_file=None):
    """
    Return a newline-separated list of host keys, excluding the current one.
    The `host_type` argument is ignored (placeholder for future filter logic).
    """
    hosts = load_hosts_json()
    current_norm = normalize_host(current_hostname)
    for host_key in hosts.keys():
        if host_key == current_norm:
            continue
        print(host_key)

def get_files_lines(hostname, config_file=None):
    """
    For debugging: print each file mapping known for this host.
    Currently, this just lists the host name.
    """
    print(f"# files for {hostname}")
    print("")

# ==========================================================
# Dotfiles symlinking
# ==========================================================

def symlink_dotfiles(config_file, hostname, dotfiles_dir, backup_dir, symlink_record, verbose=False):
    RESET   = "\033[0m"
    RED     = "\033[91m"
    GREEN   = "\033[92m"
    YELLOW  = "\033[93m"
    CYAN    = "\033[96m"

    dotfiles_dir = Path(dotfiles_dir).expanduser()
    backup_dir = Path(backup_dir).expanduser()
    symlink_record = Path(symlink_record).expanduser()

    def get_files(doc, host_key):
        files = {}
        if "files" in doc:
            files.update(doc["files"])
        if "hosts" in doc and host_key in doc["hosts"]:
            host_section = doc["hosts"][host_key]
            if "files" in host_section:
                files.update(host_section["files"])
        return files

    def resolve_realfile(src, host_variants):
        for variant in host_variants:
            candidate = dotfiles_dir / f"{src}.d" / variant
            if candidate.exists():
                return candidate
        return dotfiles_dir / src

    with open(config_file, "r", encoding="utf-8") as f:
        doc = json.load(f)

    host_key = normalize_host(hostname)
    files = get_files(doc, host_key)
    host_variants = [hostname, host_key]

    with symlink_record.open("w", encoding="utf-8") as f:
        f.write(f"# Symlinked on {datetime.now()}\n")

    print(f"{CYAN}\n=== Symlinking dotfiles from {dotfiles_dir} to {Path.home()} ==={RESET}\n")
    for src, dst in files.items():
        if dst is None or (isinstance(dst, str) and dst.lower() == "null"):
            if verbose:
                print(f"{YELLOW}⚠️  Skipping entry with null value: {src}{RESET}\n")
            continue

        dst_path_str = dst.split("#")[0].strip() if isinstance(dst, str) else str(dst)
        dst_path = Path.home() / dst_path_str
        realfile = resolve_realfile(src, host_variants)

        if not realfile.exists():
            print(f"{YELLOW}⚠️  Skipping: source not found → {realfile}{RESET}\n")
            continue

        # Backup and replace existing
        if dst_path.exists() and not dst_path.is_symlink():
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup_target = backup_dir / dst_path.name
            if dst_path.is_dir():
                shutil.copytree(dst_path, backup_target, dirs_exist_ok=True)
                shutil.rmtree(dst_path)
            else:
                shutil.copy2(dst_path, backup_target)
                dst_path.unlink()

        dst_path.parent.mkdir(parents=True, exist_ok=True)

        if dst_path.exists() or dst_path.is_symlink():
            dst_path.unlink()

        dst_path.symlink_to(realfile)

        with symlink_record.open("a", encoding="utf-8") as f:
            f.write(f"{dst_path}\n")

        if dst_path == Path.home() / ".ssh" and Path("/sbin/restorecon").exists():
            os.system(f"/sbin/restorecon -R {realfile}")

        if verbose:
            ftype = "directory" if realfile.is_dir() else "file"
            print(f"{GREEN}✔️  Symlinked {ftype}: {dst_path} → {realfile}{RESET}\n")

# ==========================================================
# Mapping copy operations
# ==========================================================

def load_mapping(mapping_path):
    with open(mapping_path) as f:
        data = json.load(f)
    return data.get("files", {}), data.get("hosts", {})

def copy_local_to_repo(mapping_path, host_key, home_dir, repo_dir, verbose=False):
    files_common, hosts = load_mapping(mapping_path)
    files_host = hosts.get(host_key, {})
    merged = dict(files_common)
    merged.update(files_host)
    home, repo = Path(home_dir).expanduser(), Path(repo_dir).expanduser()
    for src_rel, dst_rel in merged.items():
        if not dst_rel:
            continue
        src_path, dst_path = home / dst_rel, repo / src_rel
        if not src_path.exists():
            continue
        subprocess.run(["sudo", "mkdir", "-p", str(dst_path.parent)], check=True)
        rsync_cmd = ["sudo", "rsync", "-a", str(src_path) + "/", str(dst_path) + "/"] if src_path.is_dir() else ["sudo", "rsync", "-a", str(src_path), str(dst_path)]
        subprocess.run(rsync_cmd, check=True)
        if verbose:
            print(f"Copied {src_path} → {dst_path}")

def copy_repo_to_local(mapping_path, host_key, repo_dir, home_dir, verbose=False):
    files_common, hosts = load_mapping(mapping_path)
    files_host = hosts.get(host_key, {})
    merged = dict(files_common)
    merged.update(files_host)
    home, repo = Path(home_dir).expanduser(), Path(repo_dir).expanduser()
    for src_rel, dst_rel in merged.items():
        if not dst_rel:
            continue
        src_path, dst_path = repo / src_rel, home / dst_rel
        if not src_path.exists():
            continue
        subprocess.run(["sudo", "mkdir", "-p", str(dst_path.parent)], check=True)
        rsync_cmd = ["sudo", "rsync", "-a", str(src_path) + "/", str(dst_path) + "/"] if src_path.is_dir() else ["sudo", "rsync", "-a", str(src_path), str(dst_path)]
        subprocess.run(rsync_cmd, check=True)
        if verbose:
            print(f"Copied {src_path} → {dst_path}")

# ==========================================================
# Misc utilities
# ==========================================================

def get_value(query, config_file):
    doc = load_config(config_file)
    parts = query.strip(".").split(".")
    cur = doc
    for p in parts:
        if p not in cur:
            print("")
            return
        cur = cur[p]
    print(cur)

def write_json(json_str, path):
    data = json.loads(json_str)
    json_string = json.dumps(data, indent=2)
    if "--verbose" in sys.argv:
        print("\033[1;34m[DEBUG]\033[0m Writing JSON to", path)
        print(json_string)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json_string)

# ==========================================================
# Main
# ==========================================================

def main():
    if len(sys.argv) < 2:
        print("Usage: json_helper.py <command> [args...]")
        sys.exit(1)

    cmd = sys.argv[1]
    args = sys.argv[2:]

    if cmd == "get_value":
        get_value(args[0], args[1])
    elif cmd == "get_host_ip_port":
        get_host_ip_port(args[0])
    elif cmd == "get_host_field":
        get_host_field(args[0], args[1])
    elif cmd == "get_hosts_list":
        get_hosts_list(args[0], args[1])
    elif cmd == "get_files_lines":
        get_files_lines(args[0])
    elif cmd == "normalize_host":
        print(normalize_host(args[0]))
    elif cmd == "write_json":
        json_str = sys.stdin.read()
        path = args[0]
        write_json(json_str, path)
    elif cmd == "symlink_dotfiles":
        symlink_dotfiles(*args)
    elif cmd == "copy_local_to_repo":
        copy_local_to_repo(*args)
    elif cmd == "copy_repo_to_local":
        copy_repo_to_local(*args)
    elif cmd == "get_json":
        path = args[-1]
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            print(json.dumps(data))
        except FileNotFoundError:
            print(f"Error: JSON file not found → {path}", file=sys.stderr)
            sys.exit(1)
        except json.JSONDecodeError as e:
            print(f"Error parsing JSON in {path}: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        print("Unknown command:", cmd)
        sys.exit(1)

if __name__ == "__main__":
    main()
