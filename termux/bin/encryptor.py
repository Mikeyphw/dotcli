from cryptography.fernet import Fernet
import base64
import hashlib
import os
import time
import fnmatch

def generate_key(password: str) -> bytes:
    password_bytes = password.encode()
    key = hashlib.sha256(password_bytes).digest()
    return base64.urlsafe_b64encode(key)

def encrypt_filename(original_name: str, fernet: Fernet) -> str:
    return fernet.encrypt(original_name.encode()).decode()

def decrypt_filename(encrypted_name: str, fernet: Fernet) -> str:
    return fernet.decrypt(encrypted_name.encode()).decode()

def is_encrypted(filename: str, fernet: Fernet) -> bool:
    try:
        decrypt_filename(filename, fernet)
        return True
    except Exception:
        return False

def retry_file_operation(operation, *args, max_attempts=5, delay=2, dry_run=False):
    if dry_run:
        print(f"[DRY RUN] Would execute: {operation.__name__}({', '.join(map(str, args))})")
        return True

    for attempt in range(max_attempts):
        try:
            return operation(*args)
        except Exception as e:
            print(f"[✗] Attempt {attempt + 1} failed: {str(e)}")
            time.sleep(delay)
    print(f"[✗] All {max_attempts} attempts failed for operation: {args}")

def process_file(file_path: str, password: str, action: str, mode: str, dry_run=False):
    key = generate_key(password)
    fernet = Fernet(key)
    parent_dir = os.path.dirname(file_path)
    original_name = os.path.basename(file_path)

    try:
        if action == 'e':
            if is_encrypted(original_name, fernet):
                print(f"[✗] Skipping: '{original_name}' is already encrypted.")
                return

            if mode in ['both', 'content']:
                if dry_run:
                    print(f"[DRY RUN] Would encrypt content of: '{file_path}'")
                    encrypted_data = None
                else:
                    with open(file_path, 'rb') as f:
                        file_data = f.read()
                    encrypted_data = fernet.encrypt(file_data) if mode == 'both' else file_data
            else:
                encrypted_data = None

            if mode in ['both', 'filename']:
                new_name = encrypt_filename(original_name, fernet)
                new_path = os.path.join(parent_dir, new_name)
            else:
                new_name = original_name
                new_path = file_path

            if encrypted_data is not None:
                retry_file_operation(
                    lambda p, d: open(p, 'wb').write(d),
                    new_path,
                    encrypted_data,
                    dry_run=dry_run
                )
                if new_path != file_path and not dry_run and os.path.exists(file_path):
                    os.remove(file_path)

            if mode in ['filename', 'both'] and new_path != file_path:
                if not dry_run and os.path.exists(new_path):
                    print(f"[✓] Encrypted filename: '{original_name}' → '{new_name}'")
                else:
                    retry_file_operation(
                        os.rename,
                        file_path,
                        new_path,
                        dry_run=dry_run
                    )
                    print(f"[✓] Encrypted filename: '{original_name}' → '{new_name}'")
            else:
                print(f"[✓] Encrypted content of: '{original_name}'")

        elif action == 'd':
            if mode in ['both', 'filename']:
                try:
                    original_name = decrypt_filename(original_name, fernet)
                    new_path = os.path.join(parent_dir, original_name)
                except Exception as e:
                    print(f"[✗] Invalid filename encryption for '{file_path}': {str(e)}")
                    return
            else:
                new_path = file_path

            if mode in ['both', 'content']:
                if dry_run:
                    print(f"[DRY RUN] Would decrypt content of: '{file_path}'")
                    decrypted_data = None
                else:
                    with open(file_path, 'rb') as f:
                        decrypted_data = fernet.decrypt(f.read())

                retry_file_operation(
                    lambda p, d: open(p, 'wb').write(d),
                    new_path,
                    decrypted_data,
                    dry_run=dry_run
                )
                if new_path != file_path and not dry_run and os.path.exists(file_path):
                    os.remove(file_path)

            print(f"[✓] Decrypted: '{file_path}' → '{original_name}'")

    except Exception as e:
        print(f"[✗] Error processing '{file_path}': {str(e)}")

def process_directory(directory: str, password: str, action: str, recursive: bool = False,
                      mode: str = 'both', dry_run=False, glob_pattern: str = None):
    valid_modes = ['both', 'filename', 'content']
    if mode not in valid_modes:
        print(f"[✗] Invalid mode. Choose from: {', '.join(valid_modes)}")
        return

    for root, _, files in os.walk(directory if recursive else directory):
        for filename in files:
            if glob_pattern and not fnmatch.fnmatch(filename, glob_pattern):
                continue
            file_path = os.path.join(root, filename)
            if os.path.isfile(file_path):
                process_file(file_path, password, action, mode, dry_run)

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description='Advanced file encryption with filename protection'
    )
    parser.add_argument('action', choices=['e', 'd'], help='Encrypt (e) or Decrypt (d)')
    parser.add_argument('directory', nargs='?', help='Directory containing files (optional if --file is used)')
    parser.add_argument('--password', required=True, help='Encryption password')
    parser.add_argument('--recursive', action='store_true', help='Process subdirectories')
    parser.add_argument('--mode', choices=['both', 'filename', 'content'], default='both',
                        help="Encryption mode: 'both' (default), 'filename', or 'content'")
    parser.add_argument('--dry-run', action='store_true', help="Don't actually make changes, just show what would happen")
    parser.add_argument('--glob', help='Glob pattern to filter files (e.g. *.txt)')
    parser.add_argument('--file', help='Process a single file instead of a directory')

    args = parser.parse_args()

    if not args.file and not args.directory:
        parser.error("You must provide either a directory or a --file path.")

    print(f"\n🔐 Starting {args.action.upper()} operation")
    print(f"   Mode: {args.mode} | Recursive: {args.recursive} | Dry Run: {args.dry_run}")
    if args.file:
        print(f"   Single File: {args.file}")
    else:
        print(f"   Directory: {args.directory} | Glob: {args.glob}\n")

    if args.file:
        if not os.path.isfile(args.file):
            print(f"[✗] File not found: {args.file}")
        else:
            process_file(args.file, args.password, args.action, args.mode, args.dry_run)
    else:
        process_directory(
            args.directory,
            args.password,
            args.action,
            args.recursive,
            args.mode,
            args.dry_run,
            args.glob
        )

    print("\n[✔] Operation completed" + (" (DRY RUN)" if args.dry_run else ""))
