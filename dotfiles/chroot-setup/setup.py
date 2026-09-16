#!/usr/bin/env python3
# File: setup_chroot_ubuntu.py
# Purpose: Ubuntu 22.04 chroot setup with JSON config + interactive DE selection + QEMU auto handling.

import os
import platform
import subprocess
import shutil
import json
import tempfile
import atexit
import shlex
import secrets
from pathlib import Path

CONFIG_FILE = Path(__file__).parent / "config.json"

def run(cmd, check=True):
    print(f"[+] {cmd}")
    subprocess.run(cmd, shell=True, check=check)


def root_run(cmd: str, check: bool = True):
    """Run a privileged command without assuming raw mount permission in Termux."""
    if os.geteuid() == 0:
        argv = ["sh", "-c", cmd]
    elif is_termux():
        su = shutil.which("su")
        if not su:
            raise RuntimeError("root access is required for chroot mounts under Termux")
        argv = [su, "-c", cmd]
    else:
        sudo = shutil.which("sudo")
        if not sudo:
            raise RuntimeError("sudo is required for chroot mounts")
        argv = [sudo, "sh", "-c", cmd]
    print(f"[root] {cmd}")
    return subprocess.run(argv, check=check)

def is_mounted(path: Path) -> bool:
    return subprocess.run(["mountpoint", "-q", str(path)]).returncode == 0

def is_termux():
    """Detect if running in Termux (Android)."""
    return "com.termux" in os.environ.get("PREFIX", "")

def binfmt_registered():
    """Check if binfmt_misc is already handling aarch64."""
    try:
        with open("/proc/sys/fs/binfmt_misc/qemu-aarch64", "r") as f:
            return "enabled" in f.read()
    except FileNotFoundError:
        return False

def setup_qemu(chroot_dir: Path):
    """Install and prepare QEMU for ARM64 on x86_64 hosts."""
    if platform.machine() != "x86_64":
        print("[✓] Native ARM64 host detected — no QEMU required.")
        return None

    print("[*] x86_64 detected — preparing QEMU emulation for ARM64...")

    if shutil.which("qemu-aarch64-static") is None:
        print("[+] Installing qemu-user-static and binfmt-support...")
        run("sudo apt-get update -y")
        run("sudo apt-get install -y qemu-user-static binfmt-support")

    qemu_src = "/usr/bin/qemu-aarch64-static"
    qemu_dest = chroot_dir / "usr/bin/qemu-aarch64-static"
    if not qemu_dest.exists():
        qemu_dest.parent.mkdir(parents=True, exist_ok=True)
        print(f"[+] Copying {qemu_src} → {qemu_dest}")
        shutil.copy(qemu_src, qemu_dest)
        run(f"chmod +x {qemu_dest}")

    print("[✓] QEMU static binary available inside chroot.")
    return qemu_dest

def load_or_create_config():
    """Load or create a default config.json file."""
    default_config = {
        "chroot_dir": "/data/local/tmp/chrootubuntu",
        "rootfs_url": "https://cdimage.ubuntu.com/ubuntu-base/releases/22.04/release/ubuntu-base-22.04-base-arm64.tar.gz",
        "username": "droidmaster",
        "password_env": "DOTCLI_CHROOT_PASSWORD",
        "packages": "nano vim net-tools sudo git locales tzdata",
        "timezone": "America/Sao_Paulo",
        "desktop": "ask"  # ask interactively each run
    }

    if CONFIG_FILE.exists():
        with open(CONFIG_FILE) as f:
            config = json.load(f)
    else:
        config = default_config
        with open(CONFIG_FILE, "w") as f:
            json.dump(default_config, f, indent=4)
        print(f"[+] Created default config.json at {CONFIG_FILE}")

    return config


def resolve_initial_password(config: dict, credential_dir: Path) -> str:
    """Return a non-committed password for the initial chroot user.

    Preferred path: set the environment variable named by password_env. If it is
    absent, generate a one-time password and write it to a local 0600 recovery
    file outside the repository payload. Repository-default plaintext passwords
    are rejected unless the operator explicitly opts into legacy compatibility.
    """
    legacy_password = str(config.get("password", "") or "")
    if legacy_password and os.environ.get("DOTCLI_ALLOW_PLAINTEXT_CHROOT_PASSWORD") != "1":
        raise RuntimeError(
            "config.json contains a plaintext chroot password; move it to "
            f"${config.get('password_env', 'DOTCLI_CHROOT_PASSWORD')} or set "
            "DOTCLI_ALLOW_PLAINTEXT_CHROOT_PASSWORD=1 for one legacy run"
        )
    if legacy_password:
        return legacy_password

    env_name = str(config.get("password_env", "DOTCLI_CHROOT_PASSWORD") or "DOTCLI_CHROOT_PASSWORD")
    env_password = os.environ.get(env_name)
    if env_password:
        return env_password

    generated = secrets.token_urlsafe(24)
    credential_dir.mkdir(parents=True, exist_ok=True)
    credential_file = credential_dir / "initial-user-password.txt"
    fd = os.open(credential_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(generated + "\n")
    print(f"[!] Generated one-time chroot password at {credential_file}; rotate after first login.")
    return generated

def choose_desktop():
    """Interactive prompt to choose DE."""
    print("\nChoose a Desktop Environment (minimal):")
    print("  [1] XFCE4")
    print("  [2] KDE Plasma (minimal)")
    print("  [3] LXQt")
    print("  [4] None (headless server setup)")
    choice = input("Enter number [1-4]: ").strip()
    mapping = {"1": "xfce", "2": "kde", "3": "lxqt", "4": "none"}
    return mapping.get(choice, "none")

def main():
    config = load_or_create_config()

    # Detect environment
    env_type = "Termux" if is_termux() else "PC"
    arch = platform.machine()

    print(f"[✓] Environment: {env_type}")
    print(f"[✓] Architecture: {arch}")

    # Desktop selection (if set to "ask" or missing)
    desktop = config.get("desktop", "ask")
    if desktop == "ask":
        desktop = choose_desktop()
        confirm = input(f"\nProceed with '{desktop}' desktop environment? [Y/n]: ").strip().lower()
        if confirm == "n":
            desktop = "none"

    chroot_dir = Path(config["chroot_dir"])
    parent_dir = chroot_dir.parent
    parent_dir.mkdir(parents=True, exist_ok=True)
    rootfs_tar = parent_dir / f".{chroot_dir.name}.ubuntu-rootfs.tar.gz"

    def valid_rootfs(path: Path) -> bool:
        return (path / "bin/sh").is_file() and (path / "etc").is_dir() and (path / "usr").is_dir()

    def valid_archive(path: Path) -> bool:
        if not path.is_file() or path.stat().st_size <= 0:
            return False
        return subprocess.run(["tar", "-tzf", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

    # Download into a unique partial file, validate, then publish the archive cache.
    corrupt_cache = None
    if rootfs_tar.exists() and not valid_archive(rootfs_tar):
        corrupt_cache = parent_dir / f".{chroot_dir.name}.rootfs-corrupt-{os.getpid()}"
        os.replace(rootfs_tar, corrupt_cache)
    if not rootfs_tar.exists():
        fd, partial_name = tempfile.mkstemp(prefix=f".{chroot_dir.name}.rootfs-", suffix=".part", dir=parent_dir)
        os.close(fd)
        partial = Path(partial_name)
        try:
            run(f"curl --fail --location --connect-timeout 15 --max-time 1800 {shlex.quote(str(config['rootfs_url']))} -o {shlex.quote(str(partial))}")
            if not valid_archive(partial):
                raise RuntimeError("downloaded rootfs archive failed integrity validation")
            os.replace(partial, rootfs_tar)
            if corrupt_cache is not None:
                corrupt_cache.unlink(missing_ok=True)
        except Exception:
            if corrupt_cache is not None and corrupt_cache.exists() and not rootfs_tar.exists():
                os.replace(corrupt_cache, rootfs_tar)
            raise
        finally:
            partial.unlink(missing_ok=True)

    # Extract into staging and replace only an invalid/partial live rootfs after validation.
    if not valid_rootfs(chroot_dir):
        stage = Path(tempfile.mkdtemp(prefix=f".{chroot_dir.name}.extract-", dir=parent_dir))
        previous = None
        try:
            run(f"tar xpvf {shlex.quote(str(rootfs_tar))} -C {shlex.quote(str(stage))} --numeric-owner")
            if not valid_rootfs(stage):
                raise RuntimeError("rootfs extraction did not produce a complete filesystem")
            if chroot_dir.exists():
                previous = parent_dir / f".{chroot_dir.name}.partial-{os.getpid()}"
                os.replace(chroot_dir, previous)
            os.replace(stage, chroot_dir)
            if previous is not None:
                shutil.rmtree(previous, ignore_errors=True)
        except Exception:
            if previous is not None and previous.exists() and not chroot_dir.exists():
                os.replace(previous, chroot_dir)
            raise
        finally:
            if stage.exists():
                shutil.rmtree(stage, ignore_errors=True)

    os.chdir(chroot_dir)

    # Setup QEMU if needed
    qemu_path = None
    if not is_termux():
        qemu_path = setup_qemu(chroot_dir)

    # Prepare mounts. Preserve every pre-existing mount and clean only mounts created here.
    (chroot_dir / "sdcard").mkdir(parents=True, exist_ok=True)
    (chroot_dir / "dev/shm").mkdir(parents=True, exist_ok=True)
    owned_mounts: list[Path] = []

    def mount_owned(target: Path, command: str) -> None:
        if is_mounted(target):
            return
        root_run(command)
        owned_mounts.append(target)

    def cleanup_owned_mounts() -> None:
        for target in reversed(owned_mounts):
            if is_mounted(target):
                root_run(f"umount -lf {shlex.quote(str(target))}", check=False)
        owned_mounts.clear()

    atexit.register(cleanup_owned_mounts)
    mount_owned(chroot_dir / "dev", f"mount -o bind /dev {shlex.quote(str(chroot_dir / 'dev'))}")
    mount_owned(chroot_dir / "proc", f"mount -t proc /proc {shlex.quote(str(chroot_dir / 'proc'))}")
    mount_owned(chroot_dir / "sys", f"mount -t sysfs /sys {shlex.quote(str(chroot_dir / 'sys'))}")
    mount_owned(chroot_dir / "dev/pts", f"mount -t devpts devpts {shlex.quote(str(chroot_dir / 'dev/pts'))}")

    # Pick desktop package
    desktop_pkg = ""
    if desktop == "xfce":
        desktop_pkg = "xfce4 xfce4-goodies"
    elif desktop == "kde":
        desktop_pkg = "kde-plasma-desktop"
    elif desktop == "lxqt":
        desktop_pkg = "lxqt-core"

    # Build chroot commands with shell-safe literals from config.
    package_args = " ".join(shlex.quote(part) for part in shlex.split(str(config["packages"])))
    username_q = shlex.quote(str(config["username"]))
    initial_password = resolve_initial_password(config, parent_dir / f".{chroot_dir.name}.credentials")
    password_line_q = shlex.quote(f"{config['username']}:{initial_password}")
    sudo_line_q = shlex.quote(f"{config['username']} ALL=(ALL:ALL) ALL")
    timezone_q = shlex.quote(str(config["timezone"]))
    desktop_q = shlex.quote(str(desktop))
    desktop_pkg_args = " ".join(shlex.quote(part) for part in shlex.split(desktop_pkg))
    chroot_script = f"""
set -e
echo "nameserver 8.8.8.8" > /etc/resolv.conf
echo "127.0.0.1 localhost" > /etc/hosts

groupadd -g 3003 aid_inet || true
groupadd -g 3004 aid_net_raw || true
groupadd -g 1003 aid_graphics || true
usermod -g 3003 -G 3003,3004 -a _apt || true
usermod -G 3003 -a root || true

apt update -y
DEBIAN_FRONTEND=noninteractive apt upgrade -y
apt install -y {package_args}

if [ -n {shlex.quote(desktop_pkg)} ]; then
  echo "[+] Installing minimal {desktop_q} desktop..."
  apt install -y {desktop_pkg_args}
fi

ln -sf "/usr/share/zoneinfo/"{timezone_q} /etc/localtime

groupadd storage || true
groupadd wheel || true
if id -u {username_q} >/dev/null 2>&1; then
  usermod -g users -G wheel,audio,video,storage,aid_inet -a {username_q}
else
  useradd -m -g users -G wheel,audio,video,storage,aid_inet -s /bin/bash {username_q}
fi
printf '%s\n' {password_line_q} | chpasswd
grep -Fqx -- {sudo_line_q} /etc/sudoers || printf '%s\n' {sudo_line_q} >> /etc/sudoers

locale-gen en_US.UTF-8
apt-get autopurge -y snapd || true
cat <<NOSNAP > /etc/apt/preferences.d/nosnap.pref
Package: snapd
Pin: release a=*
Pin-Priority: -10
NOSNAP

echo "[✓] Chroot setup complete."
"""

    # Execute inside chroot (via QEMU if needed)
    if platform.machine() == "x86_64" and not binfmt_registered():
        chroot_cmd = f"chroot {shlex.quote(str(chroot_dir))} /usr/bin/qemu-aarch64-static /bin/bash -c {shlex.quote(chroot_script)}"
    else:
        chroot_cmd = f"chroot {shlex.quote(str(chroot_dir))} /bin/bash -c {shlex.quote(chroot_script)}"

    print("\n[+] Starting chroot configuration...")
    root_run(chroot_cmd)

    # Cleanup only mounts created by this invocation. The atexit handler also covers failures.
    print("[+] Unmounting invocation-owned chroot mounts...")
    cleanup_owned_mounts()

    print(f"[✓] Ubuntu chroot setup completed successfully ({desktop or 'no desktop'}) on {env_type} ({arch}).")

if __name__ == "__main__":
    main()
