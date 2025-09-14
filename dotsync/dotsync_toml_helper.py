#!/usr/bin/env python3
import os
import sys
import shutil
import stat
import tomlkit
import json
from pathlib import Path
from datetime import datetime

def load_config(path):
    with open(path, "r", encoding="utf-8") as f:
        return tomlkit.parse(f.read())

def normalize_host(hostname):
    """Normalize hostname: replace '.' and '-' with '_'"""
    return hostname.replace(".", "_").replace("-", "_")

def symlink_dotfiles(config_file, hostname, dotfiles_dir, backup_dir, symlink_record, verbose=False):
    from tomlkit import parse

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
        doc = parse(f.read())

    host_key = normalize_host(hostname)
    files = get_files(doc, host_key)

    host_variants = ["localhost", hostname]
    host_variants += [os.environ.get("DSHOST", ""), os.environ.get("DOMAIN", "")]
    host_variants = [v for v in host_variants if v]

    symlink_record.write_text(f"# Symlinked on {datetime.now()}\n", encoding="utf-8")
    print(f"{CYAN}\n=== Symlinking dotfiles from {dotfiles_dir} to {Path.home()} ==={RESET}\n")

    for src, dst in files.items():
        # dst may have #folder comment in TOML; ignore it
        if isinstance(dst, str):
            dst_path_str = dst.split("#")[0].strip()
        else:
            dst_path_str = str(dst)
        dst_path = Path.home() / dst_path_str
        src_path = Path(src)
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

        # Parent dirs
        dst_path.parent.mkdir(parents=True, exist_ok=True)

        # Skip self-symlink
        if dst_path.exists() and realfile.exists():
            dst_stat = dst_path.stat()
            real_stat = realfile.stat()
            if (dst_stat.st_dev, dst_stat.st_ino) == (real_stat.st_dev, real_stat.st_ino):
                if verbose:
                    print(f"{YELLOW}⚠️  Skipping self-symlink {dst_path}{RESET}\n")
                continue

        # Symlink
        if dst_path.exists() or dst_path.is_symlink():
            dst_path.unlink()
        dst_path.symlink_to(realfile)
        with symlink_record.open("a", encoding="utf-8") as f:
            f.write(f"{dst_path} -> {realfile}\n")

        # Restore SELinux context
        if dst_path == Path.home() / ".ssh" and Path("/sbin/restorecon").exists():
            os.system(f"/sbin/restorecon -R {realfile}")

        if verbose:
            ftype = "directory" if realfile.is_dir() else "file"
            print(f"{GREEN}✔️  Symlinked {ftype}: {dst_path} → {realfile}{RESET}\n")

# Utility functions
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

def get_host_ip_port(hostname, config_file):
    doc = load_config(config_file)
    host = normalize_host(hostname)
    if "hosts" in doc and host in doc["hosts"]:
        h = doc["hosts"][host]
        ip = h.get("ip", host)
        port = h.get("port", "")
        print(f"-p {port} {ip}" if port else ip)
    else:
        print(host)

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

def write_toml(json_str, path):
    data = json.loads(json_str)
    toml_doc = tomlkit.document()

    # Write [files] table for common mappings
    files_table = tomlkit.table()
    for k, v in data.get("files", {}).items():
        if v is True:
            continue  # 🚫 Skip folder entries like bin/completions/sourcing
        files_table[k] = v
        try:
            p = Path.home() / ".dotfiles" / k
            if p.is_dir() or (isinstance(v, str) and v.endswith("/")):
                files_table.value[k].comment("folder")
        except Exception:
            pass
    toml_doc["files"] = files_table

    # Write [hosts.$hostname] tables for host-specific mappings
    hosts_table = tomlkit.table()
    for host, files in data.get("hosts", {}).items():
        host_tbl = tomlkit.table()
        # files can be a dict of mappings or may contain other keys
        host_files = files.get("files", files) if isinstance(files, dict) else {}
        for f, target in host_files.items():
            if target is True:
                continue  # 🚫 Skip folder entries
            host_tbl[f] = target
            try:
                p = Path.home() / ".dotfiles" / f
                if p.is_dir() or (isinstance(target, str) and target.endswith("/")):
                    host_tbl.value[f].comment("folder")
            except Exception:
                pass
        # Preserve other host keys (like "git", "ip", etc.)
        if isinstance(files, dict):
            for hk, hv in files.items():
                if hk != "files":
                    host_tbl[hk] = hv
        hosts_table[host] = host_tbl
    toml_doc["hosts"] = hosts_table

    toml_string = tomlkit.dumps(toml_doc)

    if "--verbose" in sys.argv:
        print("[1;34m[DEBUG][0m TOML to be written to", path)
        print(toml_string)

    with open(path, "w", encoding="utf-8") as f:
        f.write(toml_string)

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
    elif cmd == "get_host_ip_port":
        get_host_ip_port(args[0], args[1])
    elif cmd == "validate_host":
        validate_host(args[0], args[1])
    elif cmd == "validate_host_type":
        validate_host_type(args[0], args[1], args[2])
    elif cmd == "get_hosts":
        get_hosts(args[0], args[1], args[2])
    elif cmd == "list_config":
        list_config(args[0])
    elif cmd == "normalize_host":
        print(normalize_host(args[0]))
    elif cmd == "write_toml":
        if len(args) == 1:
            json_str = sys.stdin.read()
            path = args[0]
        else:
            json_str = args[0]
            path = args[1]

        if "--verbose" in sys.argv:
            print("==== JSON passed to write_toml ====")
            print(json_str)
            print("===================================")

        write_toml(json_str, path)
    else:
        print("Unknown command", cmd)
        sys.exit(1)

if __name__ == "__main__":
    main()
