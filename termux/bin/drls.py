#!/data/data/com.termux/files/usr/bin/env python3

import subprocess
import sys
import base64
import hashlib
from cryptography.fernet import Fernet
from argparse import ArgumentParser
from rich import print
from rich.console import Console
from rich.table import Table

console = Console()

def generate_key(password: str) -> bytes:
    return base64.urlsafe_b64encode(hashlib.sha256(password.encode()).digest())

def decrypt_filename(encryptedname: str, fernet: Fernet) -> str:
    try:
        return fernet.decrypt(encryptedname.encode()).decode()
    except Exception:
        return "[red]✗ Failed to decrypt[/red]"

def run_rclone(remote_path: str, mode: str, rclone_path: str) -> list:
    if mode == "ls":
        result = subprocess.run([rclone_path, "ls", remote_path], capture_output=True, text=True)
        return [line.strip() for line in result.stdout.splitlines()]
    elif mode == "lsf":
        result = subprocess.run([rclone_path, "lsf", remote_path], capture_output=True, text=True)
        return [line.strip() for line in result.stdout.splitlines()]
    else:
        raise ValueError("Invalid mode. Use 'ls' or 'lsf'.")

def main():
    parser = ArgumentParser(description="Decrypt Fernet-encrypted filenames from rclone output")
    parser.add_argument("remote", help="Remote path (e.g., remote:path)")
    parser.add_argument("password", help="Decryption password")
    parser.add_argument("--mode", choices=["ls", "lsf"], default="ls", help="rclone mode: ls or lsf")
    parser.add_argument("--rclone", default=f"{os.environ['HOME']}/.local/bin/rclone", help="Path to rclone binary")

    args = parser.parse_args()
    key = generate_key(args.password)
    fernet = Fernet(key)

    lines = run_rclone(args.remote, args.mode, args.rclone)

    table = Table(title=f"🔐 Decryption Results ({args.mode.upper()})", show_lines=True)
    table.add_column("Size" if args.mode == "ls" else "Index", style="cyan", justify="right")
    table.add_column("Original Name", style="yellow")
    table.add_column("Decrypted Name", style="green")

    for idx, line in enumerate(lines):
        if args.mode == "ls":
            size, name = line.split(maxsplit=1)
        else:
            size, name = str(idx + 1), line

        if name.startswith("gAA"):
            decrypted = decrypt_filename(name, fernet)
        else:
            decrypted = "[dim]unchanged[/dim]"

        table.add_row(size, name, decrypted)

    console.print(table)

if __name__ == "__main__":
    import os
    main()
