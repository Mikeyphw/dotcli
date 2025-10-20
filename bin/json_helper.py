#!/usr/bin/env python3
import os
import sys
import shutil
import json
import subprocess
from pathlib import Path
from datetime import datetime

# ---------------------------
# Loaders
# ---------------------------

def load_config(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def load_hosts_json():
    """Load hosts.json from the same directory as this script"""
    script_dir = Path(__file__).resolve().parent
    hosts_path = script_dir / "hosts.json"
    if not hosts_path.exists():
        print(f"Error: hosts.json not found at {hosts_path}", file=sys.stderr)
        sys.exit(1)
    with open(hosts_path, "r", encoding="utf-8") as f:
        return json.load(f)

# ---------------------------
# Helpers
# ---------------------------

def normalize_host(hostname):
    """Normalize hostname: replace '.' and '-' with '_'"""
    return hostname.replace(".", "_").replace("-", "_")

# ---------------------------
# Dotfiles symlinking
# ---------------------------

def symlink_dotfiles(config_file, hostname, dotfiles_dir, backup_dir, symlink_record, verbose=False):
    RESET   = "[0m"
    RED     = "[91m"
    GREEN   = "[92m"
    YELLOW  = "[93m"
    CYAN    = "[96m"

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

    host_variants = ["localhost", hostname]
    host_variants += [os.environ.get("DSHOST", ""), os.environ.get("DOMAIN", "")]
    host_variants = [v for v in host_variants if v]

    # Overwrite symlink record file with header
    with symlink_record.open("w", encoding="utf-8") as f:
        f.write(f"# Symlinked on {datetime.now()}\n")

    print(f"{CYAN}\n=== Symlinking dotfiles from {dotfiles_dir} to {Path.home()} ==={RESET}\n")
    for src, dst in files.items():
        if dst is None or (isinstance(dst, str) and dst.lower() == "null"):
            if verbose:
                print(f"{YELLOW}⚠️  Skipping entry with null value: {src}{RESET}\n")
            continue

        if isinstance(dst, str):
            dst_path_str = dst.split("#")[0].strip()
        else:
            dst_path_str = str(dst)
        dst_path = Path.home() / dst_path_str
        realfile = resolve_realfile(src, host_variants)

        if not realfile.exists():
            print(f"{YELLOW}⚠️  Skipping: source not found → {realfile}{RESET}\n")
            continue

        # Backup existing non-symlink
        if dst_path.exists() and not dst_path.is_symlink():
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup_target = backup_dir / dst_path.name
            if dst_path.is_dir():
                shutil.copytree(dst_path, backup_target)
                shutil.rmtree(dst_path)
            else:
                shutil.copy2(dst_path, backup_target)
                dst_path.unlink()

        dst_path.parent.mkdir(parents=True, exist_ok=True)

        # Skip self-symlink
        if dst_path.exists() and realfile.exists():
            dst_stat = dst_path.stat()
            real_stat = realfile.stat()
            if (dst_stat.st_dev, dst_stat.st_ino) == (real_stat.st_dev, real_stat.st_ino):
                if verbose:
                    print(f"{YELLOW}⚠️  Skipping self-symlink {dst_path}{RESET}\n")
                continue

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

# ---------------------------
# Host-related (always from hosts.json)
# ---------------------------

def get_host_ip_port(hostname, config_file=None):
    hosts = load_hosts_json()
    host = normalize_host(hostname)
    if host in hosts:
        h = hosts[host]
        ip = h.get("ip", host)
        port = h.get("port", "")
        print(f"-p {port} {ip}" if port else ip)
    else:
        print(host)

def get_host_field(host, field, config_file=None):
    hosts = load_hosts_json()
    if host in hosts:
        val = hosts[host].get(field)
        if val is None and field == "port":
            val = 22
        print(val if val is not None else "")
    else:
        print("")

# Utility functions

def load_mapping(mapping_path):
    with open(mapping_path) as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as e:
            print(f"JSON error: {e}")
            print(f"File content around error: {f.read()[e.pos-10:e.pos+10]}")  # Show context
            raise
    files_common = data.get("files", {})
    hosts = data.get("hosts", {})
    return files_common, hosts

def copy_local_to_repo(mapping_path, host_key, home_dir, repo_dir, verbose=False):
    files_common, hosts = load_mapping(mapping_path)
    files_host = hosts.get(host_key, {})
    merged = dict(files_common)
    merged.update(files_host)

    home = Path(home_dir).expanduser()
    repo = Path(repo_dir).expanduser()

    for src_rel, dst_rel in merged.items():
        if dst_rel is None or (isinstance(dst_rel, str) and dst_rel.lower() == "null"):
            if verbose:
                print(f"Skipping null mapping for {src_rel}")
            continue

        src_path = home / dst_rel
        dst_path = repo / src_rel

        if not src_path.exists():
            if verbose:
                print(f"Source local path {src_path} does not exist, skipping")
            continue

        # Ensure parent directory exists (using sudo)
        parent_cmd = ['sudo', 'mkdir', '-p', str(dst_path.parent)]
        if verbose:
            print(f"Running: {' '.join(parent_cmd)}")
        result = subprocess.run(parent_cmd, capture_output=not verbose, check=True)

        # Remove existing destination if it exists (using sudo)
        if dst_path.exists():
            rm_flags = '-rf' if src_path.is_dir() else '-f'
            rm_cmd = ['sudo', 'rm', rm_flags, str(dst_path)]
            if verbose:
                print(f"Running: {' '.join(rm_cmd)}")
            subprocess.run(rm_cmd, capture_output=not verbose, check=True)

        # Copy using rsync with sudo (preserves symlinks)
        if src_path.is_dir():
            rsync_cmd = ['sudo', 'rsync', '-a', f"{src_path}/", f"{dst_path}/"]
        else:
            rsync_cmd = ['sudo', 'rsync', '-a', str(src_path), str(dst_path)]
        if verbose:
            print(f"Running: {' '.join(rsync_cmd)}")
        result = subprocess.run(rsync_cmd, capture_output=not verbose, check=True)

        if verbose:
            print(f"Copied local {src_path} → repo {dst_path}")

def copy_repo_to_local(mapping_path, host_key, repo_dir, home_dir, verbose=False):
    files_common, hosts = load_mapping(mapping_path)
    files_host = hosts.get(host_key, {})
    merged = dict(files_common)
    merged.update(files_host)

    home = Path(home_dir).expanduser()
    repo = Path(repo_dir).expanduser()

    for src_rel, dst_rel in merged.items():
        if dst_rel is None or (isinstance(dst_rel, str) and dst_rel.lower() == "null"):
            if verbose:
                print(f"Skipping null mapping for {src_rel}")
            continue

        src_path = repo / src_rel
        dst_path = home / dst_rel

        if not src_path.exists():
            if verbose:
                print(f"Source repo path {src_path} does not exist, skipping")
            continue

        # Ensure parent directory exists (using sudo)
        parent_cmd = ['sudo', 'mkdir', '-p', str(dst_path.parent)]
        if verbose:
            print(f"Running: {' '.join(parent_cmd)}")
        result = subprocess.run(parent_cmd, capture_output=not verbose, check=True)

        # Remove existing destination if it exists (using sudo)
        if dst_path.exists():
            rm_flags = '-rf' if src_path.is_dir() else '-f'
            rm_cmd = ['sudo', 'rm', rm_flags, str(dst_path)]
            if verbose:
                print(f"Running: {' '.join(rm_cmd)}")
            subprocess.run(rm_cmd, capture_output=not verbose, check=True)

        # Copy using rsync with sudo (preserves symlinks)
        if src_path.is_dir():
            rsync_cmd = ['sudo', 'rsync', '-a', f"{src_path}/", f"{dst_path}/"]
        else:
            rsync_cmd = ['sudo', 'rsync', '-a', str(src_path), str(dst_path)]
        if verbose:
            print(f"Running: {' '.join(rsync_cmd)}")
        result = subprocess.run(rsync_cmd, capture_output=not verbose, check=True)

        if verbose:
            print(f"Copied repo {src_path} → local {dst_path}")

def extract_mapping(mapping_path, host_key):
    with open(mapping_path, 'r') as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as e:
            print(f"JSON error: {e}")
            print(f"File content around error: {f.read()[e.pos-10:e.pos+10]}")  # Show context
            raise

    files_common = data.get("common", {})
    hosts = data.get("hosts", {})
    files_host = hosts.get(host_key, {})

    merged = dict(files_common)
    merged.update(files_host)

    for src, dst in merged.items():
        if dst is None or (isinstance(dst, str) and dst.lower() == "null"):
            continue
        print(f"{src}:{dst}")


def rsync_files(mapping_path, host_key, repo_dir, remote_addr, remote_repo_dir, ssh_opts="", verbose=False):
    files_common, hosts = load_mapping(mapping_path)
    files_host = hosts.get(host_key, {})
    merged = dict(files_common)
    merged.update(files_host)

    repo = Path(repo_dir).expanduser()

    for src_rel, dst_rel in merged.items():
        if dst_rel is None or (isinstance(dst_rel, str) and dst_rel.lower() == "null"):
            if verbose:
                print(f"Skipping null mapping for {src_rel}")
            continue

        local_path = repo / src_rel
        remote_path = f"{remote_addr}:{remote_repo_dir}/{src_rel}"

        if not local_path.exists():
            if verbose:
                print(f"Local repo file {local_path} does not exist, skipping rsync")
            continue

        cmd = [
            "rsync",
            "-azc",  # archive, compress, checksum
            "-e", f"ssh {ssh_opts}",
            str(local_path),
            remote_path
        ]
        if verbose:
            print(f"Running: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=not verbose)
        if result.returncode == 0:
            if verbose:
                print(f"Rsync succeeded for {src_rel}")
        else:
            print(f"Rsync failed for {src_rel}: {result.stderr.decode()}")


def get_value(query, config_file):
    doc = load_config(config_file)
    parts = query.strip(".").split(".")
    cur = doc
    for p in parts:
        if p not in cur:
            return ""
        cur = cur[p]
    print(cur)

def get_json(query, config_file):
    verbose = "--verbose" in sys.argv
    doc = load_config(config_file)

    if verbose:
        print(f"[DEBUG] Loaded config file: {config_file}")
        print(f"[DEBUG] Query received: '{query}'")

    if query in ("", "."):
        if verbose:
            print("[DEBUG] Returning entire config as JSON")
        print(json.dumps(doc))
        return

    parts = query.strip(".").split(".")
    cur = doc

    for p in parts:
        if verbose:
            print(f"[DEBUG] Looking up key: '{p}'")
        if p not in cur:
            if verbose:
                print(f"[DEBUG] Key '{p}' not found. Returning empty dict.")
            print("{}")
            return
        cur = cur[p]

    if verbose:
        print("[DEBUG] Query result:")
        print(json.dumps(cur, indent=2))
    print(json.dumps(cur))

def get_files(hostname, config_file):
    doc = load_config(config_file)
    host = normalize_host(hostname)
    files = {}

    # Add common files
    if "files" in doc:
        files.update(doc["files"])

    # Add host-specific files
    if "hosts" in doc and host in doc["hosts"]:
        host_section = doc["hosts"][host]
        # host_section may have a "files" key or be a flat dict
        if isinstance(host_section, dict):
            if "files" in host_section:
                files.update(host_section["files"])
            else:
                files.update(host_section)
    print(json.dumps(files))

def get_files_lines(hostname, config_file):
    doc = load_config(config_file)
    host = normalize_host(hostname)
    files = {}
    if "files" in doc:
        files.update(doc["files"])
    if "hosts" in doc and host in doc["hosts"]:
        files.update(doc["hosts"][host].get("files", {}))
    for k, v in files.items():
        print(f"{k}:{v}")

def get_hosts_list(htype, hostname, config_file):
    doc = load_config(config_file)
    hosts = []
    if "hosts" in doc:
        for h, v in doc["hosts"].items():
            if v.get("ip") is None:
                continue
            if htype == "masters":
                git_val = v.get("git")
                if git_val not in ("ANY", "NONE"):
                    hosts.append(h)
            else:
                tval = v.get(htype)
                if tval == "ANY" or tval == hostname:
                    hosts.append(h)
    print("\n".join(hosts))

def validate_host(hostname, config_file):
    doc = load_config(config_file)
    host = normalize_host(hostname)
    print("true" if "hosts" in doc and host in doc["hosts"] else "false")

def validate_host_type(htype, hostname, config_file):
    doc = load_config(config_file)
    host = normalize_host(hostname)
    if "hosts" in doc and host in doc["hosts"]:
        types = doc["hosts"][host].get("type", [])
        if isinstance(types, str):
            types = [types]
        print("true" if htype in types else "false")
    else:
        print("false")

def get_hosts(htype, hostname, config_file):
    doc = load_config(config_file)
    hosts = []
    if "hosts" in doc:
        for h, v in doc["hosts"].items():
            types = v.get("type", [])
            if isinstance(types, str):
                types = [types]
            if htype in types:
                hosts.append(h)
    print("\n".join(hosts))

def list_config(config_file):
    doc = load_config(config_file)
    print("Configured hosts:")
    if "hosts" in doc:
        for h, v in doc["hosts"].items():
            print(f"  {h}: {dict(v)}")

def write_json(json_str, path):
    data = json.loads(json_str)

    # Write JSON pretty-printed
    json_string = json.dumps(data, indent=2)

    if "--verbose" in sys.argv:
        print("\033[1;34m[DEBUG]\033[0m JSON to be written to", path)
        print(json_string)

    with open(path, "w", encoding="utf-8") as f:
        f.write(json_string)

# ---------------------------
# Main
# ---------------------------

def main():
    cmd = sys.argv[1]
    args = sys.argv[2:]
    if cmd == "get_value":
        get_value(args[0], args[1])
    elif cmd == "get_json":
        get_json(args[0], args[1])
    elif cmd == "get_files":
        get_files(args[0], args[1])
    elif cmd == "get_files_lines":
        get_files_lines(args[0], args[1])
    elif cmd == "symlink_dotfiles":
        symlink_dotfiles(*args)
    elif cmd == "extract_mapping":
        extract_mapping(*args)
    elif cmd == "copy_local_to_repo":
        copy_local_to_repo(*args)
    elif cmd == "copy_repo_to_local":
        copy_repo_to_local(*args)
    elif cmd == "get_host_ip_port":
        get_host_ip_port(args[0])
    elif cmd == "validate_host":
        validate_host(args[0])
    elif cmd == "validate_host_type":
        validate_host_type(args[0], args[1], args[2])
    elif cmd == "get_hosts":
        get_hosts(args[0], args[1], args[2])
    elif cmd == "list_config":
        list_config()
    elif sys.argv[1] == "get_hosts_list":
        htype = sys.argv[2]
        hostname = sys.argv[3]
        config_file = sys.argv[4]
        get_hosts_list(htype, hostname, config_file)
    elif sys.argv[1] == "get_host_field":
        host = sys.argv[2]
        field = sys.argv[3]
        get_host_field(host, field)
    elif cmd == "normalize_host":
        print(normalize_host(args[0]))
    elif cmd == "write_json":
        if len(args) == 1:
            json_str = sys.stdin.read()
            path = args[0]
        else:
            json_str = args[0]
            path = args[1]
        write_json(json_str, path)
    else:
        print("Unknown command", cmd)
        sys.exit(1)

if __name__ == "__main__":
    main()
