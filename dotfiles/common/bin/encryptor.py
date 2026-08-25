#!/usr/bin/env python3

import os
import time
import base64
import hashlib
import fnmatch
import argparse
import tempfile
import tempfile
from cryptography.fernet import Fernet

# 🎨 Color output
def color_text(text, color):
    colors = {
        "green": "\033[92m",
        "red": "\033[91m",
        "blue": "\033[94m",
        "yellow": "\033[93m",
        "reset": "\033[0m"
    }
    return f"{colors.get(color, '')}{text}{colors['reset']}"

def log_success(msg): print(color_text(f"[✓] {msg}", "green"))
def log_failure(msg): print(color_text(f"[✗] {msg}", "red"))
def log_info(msg):    print(color_text(f"[~] {msg}", "blue"))
def log_warning(msg): print(color_text(f"[!] {msg}", "yellow"))

# 🔐 Encryption helpers
ENCRYPTED_PREFIX = "__enc__"

def generate_key(password):
    return base64.urlsafe_b64encode(hashlib.sha256(password.encode()).digest())

def encrypt_filename(name, fernet):
    return ENCRYPTED_PREFIX + fernet.encrypt(name.encode()).decode()

def decrypt_filename(name, fernet):
    if not name.startswith(ENCRYPTED_PREFIX):
        raise ValueError("Not an encrypted filename")
    return fernet.decrypt(name[len(ENCRYPTED_PREFIX):].encode()).decode()

def is_encrypted(name):
    return name.startswith(ENCRYPTED_PREFIX)

def retry(operation, *args, max_attempts=5, delay=1, dry_run=False):
    if dry_run:
        log_info(f"[DRY RUN] Would execute: {operation.__name__}({', '.join(map(str, args))})")
        return True
    for attempt in range(max_attempts):
        try:
            return operation(*args)
        except Exception as e:
            log_warning(f"Attempt {attempt+1} failed: {e}")
            time.sleep(delay)
    log_failure(f"All attempts failed for: {args}")
    return False


def atomic_write_bytes(path, data):
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data); handle.flush(); os.fsync(handle.fileno())
        os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except FileNotFoundError: pass
        raise

def ensure_destination_free(source, destination):
    if destination != source and (os.path.exists(destination) or os.path.islink(destination)):
        raise FileExistsError(f"destination already exists: {destination}")


def atomic_write_bytes(path, data):
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data); handle.flush(); os.fsync(handle.fileno())
        os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except FileNotFoundError: pass
        raise

def ensure_destination_free(source, destination):
    if destination != source and (os.path.exists(destination) or os.path.islink(destination)):
        raise FileExistsError(f"destination already exists: {destination}")

# 📁 File processor
def process_file(path, password, action, mode, dry_run=False):
    key = generate_key(password)
    fernet = Fernet(key)
    dir_path = os.path.dirname(path)
    base_name = os.path.basename(path)
    new_path = path

    try:
        if action == 'e':
            if is_encrypted(base_name):
                log_warning(f"Already encrypted: {base_name}")
                return

            encrypted_data = None
            if mode in ['both', 'content'] and not dry_run:
                with open(path, 'rb') as f:
                    encrypted_data = fernet.encrypt(f.read())

            if mode in ['both', 'filename']:
                new_name = encrypt_filename(base_name, fernet)
                new_path = os.path.join(dir_path, new_name)

            if new_path != path and not dry_run:
                ensure_destination_free(path, new_path)
            if encrypted_data:
                if not dry_run:
                    atomic_write_bytes(new_path, encrypted_data)
                if new_path != path and not dry_run and os.path.exists(path):
                    os.remove(path)
            elif mode in ['filename', 'both'] and os.path.exists(path):
                retry(os.rename, path, new_path, dry_run=dry_run)

            log_success(f"Encrypted: {path} → {new_path}")

        elif action == 'd':
            if mode in ['both', 'filename']:
                try:
                    new_name = decrypt_filename(base_name, fernet)
                    new_path = os.path.join(dir_path, new_name)
                    if new_path != path and not dry_run and os.path.exists(path):
                        ensure_destination_free(path, new_path)
                        retry(os.rename, path, new_path, dry_run=dry_run)
                    log_success(f"Decrypted filename: {base_name} → {new_name}")
                except Exception as e:
                    log_failure(f"Filename decryption failed: {e}")
                    return

            if mode in ['both', 'content'] and not dry_run:
                try:
                    with open(new_path, 'rb') as f:
                        decrypted_data = fernet.decrypt(f.read())
                    atomic_write_bytes(new_path, decrypted_data)
                    log_success(f"Decrypted content: {new_path}")
                except Exception as e:
                    log_failure(f"Content decryption failed: {e}")
                    return

    except Exception as e:
        log_failure(f"Error processing {path}: {e}")

# 🔁 Directory walker
def process_directory(directory, password, action, recursive=False, mode='both', dry_run=False, glob=None):
    if mode not in ['both', 'filename', 'content']:
        log_failure("Invalid mode. Choose from: both, filename, content")
        return

    walker = os.walk(directory) if recursive else [(directory, [], os.listdir(directory))]
    for root, _, files in walker:
        for name in files:
            if glob and not fnmatch.fnmatch(name, glob):
                continue
            full_path = os.path.join(root, name)
            if os.path.isfile(full_path):
                process_file(full_path, password, action, mode, dry_run)

# 🚀 Main
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=color_text("🔐 Fancy File Encryptor", "blue"))
    parser.add_argument('-a', '--action', choices=['e', 'd'], required=True, help='Encrypt (e) or Decrypt (d)')
    parser.add_argument('-d', '--directory', required=True, help='Target directory')
    parser.add_argument('-p', '--password', required=True, help='Encryption password')
    parser.add_argument('-r', '--recursive', action='store_true', help='Include subdirectories')
    parser.add_argument('-m', '--mode', choices=['both', 'filename', 'content'], default='both', help='Encryption mode')
    parser.add_argument('-n', '--dry-run', action='store_true', help='Simulate actions')
    parser.add_argument('-g', '--glob', help='Filter files by pattern (e.g. *.mp4)')
    parser.add_argument('--force', action='store_true', help='Skip confirmation prompt')

    args = parser.parse_args()

    if not args.dry_run and not args.force:
        confirm = input(color_text("⚠️ This will modify and possibly delete files. Proceed? (y/N): ", "yellow"))
        if confirm.lower() != 'y':
            print(color_text("Operation cancelled.", "red"))
            exit(0)

    print("\n" + color_text(f"🔐 Starting {'ENCRYPTION' if args.action == 'e' else 'DECRYPTION'}", "yellow"))
    print(color_text(f"   Directory: {args.directory} | Mode: {args.mode} | Recursive: {args.recursive} | Dry Run: {args.dry_run}\n", "blue"))

    process_directory(args.directory, args.password, args.action, args.recursive, args.mode, args.dry_run, args.glob)

    print(color_text("\n🎉 Operation completed" + (" (DRY RUN)" if args.dry_run else ""), "green"))
