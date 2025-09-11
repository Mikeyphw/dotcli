from cryptography.fernet import Fernet
import base64
import hashlib
import os
import time
import fnmatch

# 🖌️ Fancy output helpers
def color_text(text, color):
    colors = {
        "green": "\033[92m",
        "red": "\033[91m",
        "blue": "\033[94m",
        "yellow": "\033[93m",
        "reset": "\033[0m"
    }
    return f"{colors.get(color, '')}{text}{colors['reset']}"

def log_success(message):
    print(color_text(f"[✓] {message}", "green"))

def log_failure(message):
    print(color_text(f"[✗] {message}", "red"))

def log_info(message):
    print(color_text(f"[~] {message}", "blue"))

def log_warning(message):
    print(color_text(f"[!] {message}", "yellow"))

# 🔐 Crypto utilities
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

def retry_file_operation(operation, *args, max_attempts=5, delay=1, dry_run=False):
    if dry_run:
        log_info(f"[DRY RUN] Would execute: {operation.__name__}({', '.join(map(str, args))})")
        return True

    for attempt in range(max_attempts):
        try:
            return operation(*args)
        except Exception as e:
            log_warning(f"Attempt {attempt + 1} failed: {str(e)}")
            time.sleep(delay)
    log_failure(f"All {max_attempts} attempts failed for operation: {args}")
    return False

# 📂 Main file processor
def process_file(file_path: str, password: str, action: str, mode: str, dry_run=False):
    key = generate_key(password)
    fernet = Fernet(key)
    parent_dir = os.path.dirname(file_path)
    current_name = os.path.basename(file_path)
    new_path = file_path

    try:
        if action == 'e':
            if is_encrypted(current_name, fernet):
                log_warning(f"Skipping: '{current_name}' is already encrypted.")
                return

            encrypted_data = None
            if mode in ['both', 'content']:
                if dry_run:
                    log_info(f"[DRY RUN] Would encrypt content of: '{file_path}'")
                else:
                    with open(file_path, 'rb') as f:
                        file_data = f.read()
                    encrypted_data = fernet.encrypt(file_data)

            if mode in ['both', 'filename']:
                encrypted_name = encrypt_filename(current_name, fernet)
                new_path = os.path.join(parent_dir, encrypted_name)
            else:
                encrypted_name = current_name
                new_path = file_path

            if encrypted_data is not None:
                success = retry_file_operation(
                    lambda p, d: open(p, 'wb').write(d),
                    new_path,
                    encrypted_data,
                    dry_run=dry_run
                )
                if success and new_path != file_path and not dry_run and os.path.exists(file_path):
                    os.remove(file_path)

            if mode == 'content':
                log_success(f"Encrypted content of: '{current_name}'")
            elif mode == 'both':
                log_success(f"Encrypted: '{file_path}' → '{new_path}'")

            if mode in ['filename', 'both'] and os.path.exists(file_path):
                retry_file_operation(
                    os.rename,
                    file_path,
                    new_path,
                    dry_run=dry_run
                )
                log_success(f"Encrypted filename: '{current_name}' → '{encrypted_name}'")

        elif action == 'd':
            decrypted_name = current_name
            if mode in ['both', 'filename']:
                try:
                    decrypted_name = decrypt_filename(current_name, fernet)
                    new_path = os.path.join(parent_dir, decrypted_name)
                    if new_path != file_path and not dry_run and os.path.exists(file_path):
                        retry_file_operation(
                            os.rename,
                            file_path,
                            new_path,
                            dry_run=dry_run
                        )
                    log_success(f"Decrypted filename: '{current_name}' → '{decrypted_name}'")
                except Exception as e:
                    log_failure(f"Invalid filename encryption for '{file_path}': {str(e)}")
                    return
            else:
                new_path = file_path

            decrypted_data = None
            if mode in ['both', 'content']:
                if dry_run:
                    log_info(f"[DRY RUN] Would decrypt content of: '{new_path}'")
                else:
                    try:
                        with open(new_path, 'rb') as f:
                            decrypted_data = fernet.decrypt(f.read())
                        log_success(f"Decrypted content for: '{new_path}'")
                    except Exception as e:
                        log_failure(f"Error decrypting content of '{new_path}': {str(e)}")
                        return

                    success = retry_file_operation(
                        lambda p, d: open(p, 'wb').write(d),
                        new_path,
                        decrypted_data,
                        dry_run=dry_run
                    )
                    if success and new_path != file_path and not dry_run and os.path.exists(file_path):
                        os.remove(file_path)

            log_success(f"Decrypted: '{file_path}' → '{new_path}'")

    except Exception as e:
        log_failure(f"Error processing '{file_path}': {str(e)}")

# 🔁 Directory walker
def process_directory(directory: str, password: str, action: str, recursive: bool = False, mode: str = 'both', dry_run=False, glob_pattern: str = None):
    valid_modes = ['both', 'filename', 'content']
    if mode not in valid_modes:
        log_failure(f"Invalid mode. Choose from: {', '.join(valid_modes)}")
        return

    for root, _, files in os.walk(directory if recursive else directory):
        for filename in files:
            if glob_pattern and not fnmatch.fnmatch(filename, glob_pattern):
                continue
            file_path = os.path.join(root, filename)
            if os.path.isfile(file_path):
                process_file(file_path, password, action, mode, dry_run)

# 🚀 Main entry
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=color_text('🔐 Fancy File Encryptor', 'blue'))
    parser.add_argument('-a', '--action', choices=['e', 'd'], required=True, help='Encrypt (e) or Decrypt (d)')
    parser.add_argument('-d', '--directory', required=True, help='Directory containing files')
    parser.add_argument('-p', '--password', required=True, help='Encryption password')
    parser.add_argument('-r', '--recursive', action='store_true', help='Process subdirectories')
    parser.add_argument('-m', '--mode', choices=['both', 'filename', 'content'], default='both',
                        help="Encryption mode: 'both' (default), 'filename', or 'content'")
    parser.add_argument('-n', '--dry-run', action='store_true', help="Show actions without applying them")
    parser.add_argument('-g', '--glob-pattern', help='Optional file match pattern (e.g., *.mp4)')

    args = parser.parse_args()

    print("\n" + color_text(f"🔐 Starting {'ENCRYPTION' if args.action == 'e' else 'DECRYPTION'} in '{args.directory}'", "yellow"))
    print(color_text(f"   Mode: {args.mode} | Recursive: {args.recursive} | Dry Run: {args.dry_run} | Glob: {args.glob_pattern}\n", "blue"))

    process_directory(
        args.directory,
        args.password,
        args.action,
        args.recursive,
        args.mode,
        args.dry_run,
        args.glob_pattern
    )

    print(color_text("\n🎉 Operation completed" + (" (DRY RUN)" if args.dry_run else ""), "green"))
