#!/usr/bin/env python3
"""
Rsync module for syncing dotfiles and executing commands on remote hosts via SSH.
"""

import argparse
import http.client
import os
import subprocess
import shlex
import urllib.request
import urllib.error
import time
from pathlib import Path
from .paths import DOTFILES_DIR, DOTCLI_DIR, hosts_file, legacy_hosts_files
from .config_io import load_validated_yaml_with_legacy_migration
from .config_validation import format_config_error, validate_hosts_config
from .invariants import enabled_host_names
from rich.console import Console

from .errors import ValidationError
from .results import OperationResult

HostRef = str | dict
TERMUX_HOST_NAMES = {"termux", "termux_root"}


def _load_hosts_config() -> dict[str, dict]:
    try:
        data = load_validated_yaml_with_legacy_migration(
            hosts_file(), legacy_hosts_files(), validate_hosts_config
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ValueError(format_config_error(exc, hosts_file())) from exc
    return dict(data)


def _metadata_from_ref(host_or_metadata: HostRef) -> dict:
    if isinstance(host_or_metadata, dict):
        return host_or_metadata
    return get_host_metadata(str(host_or_metadata))


def _host_kind(host_or_metadata: HostRef) -> str:
    host_name = str(host_or_metadata) if isinstance(host_or_metadata, str) else ""
    metadata = _metadata_from_ref(host_or_metadata)
    kind = metadata.get("kind")
    if kind:
        return str(kind)
    if metadata.get("chroot_path"):
        return "chroot"
    if host_name in TERMUX_HOST_NAMES:
        return "termux"
    if "chroot" in host_name:
        return "chroot"
    return "standard"


def is_termux_host(host_or_metadata: HostRef) -> bool:
    return _host_kind(host_or_metadata) == "termux"


def is_chroot_host(host_or_metadata: HostRef) -> bool:
    return _host_kind(host_or_metadata) == "chroot"


def is_termux_related_host(host_or_metadata: HostRef) -> bool:
    return is_termux_host(host_or_metadata) or is_chroot_host(host_or_metadata)


def _wake_method(host_or_metadata: HostRef) -> str:
    metadata = _metadata_from_ref(host_or_metadata)
    method = metadata.get("wake_method")
    if isinstance(method, str) and method:
        return method
    if isinstance(metadata.get("wake_port"), int):
        return "http_post"
    if is_termux_host(host_or_metadata):
        return "send_command"
    return "none"


def _uses_wake(host_or_metadata: HostRef) -> bool:
    return _wake_method(host_or_metadata) in {"http_post", "send_command"}


def _should_attempt_wake(exc: subprocess.CalledProcessError) -> bool:
    return exc.returncode == 255


def _ssh_host_for(metadata: dict[str, str]) -> str | None:
    ssh_host = metadata.get("ssh_host")
    if isinstance(ssh_host, str) and ssh_host:
        return ssh_host
    user = metadata.get("user")
    ip = metadata.get("ip")
    if isinstance(ip, str) and ip:
        host_part = ip
        if isinstance(user, str) and user:
            host_part = f"{user}@{host_part}"
        return host_part
    return None


def _ssh_command_for(metadata: dict[str, str], remote_command: str) -> list[str] | None:
    ssh_host = metadata.get("ssh_host")
    if isinstance(ssh_host, str) and ssh_host:
        return ["ssh", ssh_host, remote_command]
    ssh_target = _ssh_host_for(metadata)
    if not ssh_target:
        return None
    cmd = ["ssh"]
    port = metadata.get("port")
    if isinstance(port, int):
        cmd.extend(["-p", str(port)])
    cmd.extend([ssh_target, remote_command])
    return cmd


def _ssh_test_cmd(metadata: dict[str, str]) -> list[str] | None:
    ssh_host = metadata.get("ssh_host")
    if isinstance(ssh_host, str) and ssh_host:
        return [
            "ssh",
            "-o",
            "ConnectTimeout=2",
            "-o",
            "BatchMode=yes",
            ssh_host,
            "date",
        ]
    ip = metadata.get("ip")
    if not isinstance(ip, str) or not ip:
        return None
    cmd = ["ssh", "-o", "ConnectTimeout=2", "-o", "BatchMode=yes"]
    port = metadata.get("port")
    if isinstance(port, int):
        cmd.extend(["-p", str(port)])
    user = metadata.get("user")
    host_part = f"{user}@{ip}" if isinstance(user, str) and user else ip
    cmd.extend([host_part, "date"])
    return cmd


def _wait_for_ssh(host: str, metadata: dict, verbose: bool, wake_label: str) -> bool:
    console = Console()
    if verbose:
        console.print(
            f"[blue]{wake_label} sent for {host}, waiting for SSH to become available[/blue]"
        )
    test_cmd = _ssh_test_cmd(metadata)
    if not test_cmd:
        if verbose:
            console.print(f"[yellow]No SSH test command available for {host}[/yellow]")
        return False
    for _ in range(30):
        time.sleep(1)
        try:
            subprocess.run(test_cmd, capture_output=True, check=True, timeout=5)
            if verbose:
                console.print(f"[green]SSH connection to {host} restored[/green]")
            return True
        except subprocess.CalledProcessError:
            continue
    if verbose:
        console.print(
            f"[red]SSH connection to {host} not restored after {wake_label}[/red]"
        )
    return False


def _http_post_termux_trigger(host: str, metadata: dict, verbose: bool) -> bool:
    console = Console()
    ip = metadata.get("ip")
    port = metadata.get("wake_port")
    if not isinstance(ip, str) or not ip or not isinstance(port, int):
        if verbose:
            console.print(
                f"[yellow]No IP/wake port for {host}, skipping HTTP wake trigger[/yellow]"
            )
        return False
    url = f"http://{ip}:{port}"
    request = urllib.request.Request(
        url,
        data=b"wake-ssh",
        method="POST",
        headers={"Content-Type": "text/plain"},
    )
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            response.read()
    except (
        urllib.error.URLError,
        http.client.HTTPException,
        TimeoutError,
        OSError,
    ) as exc:
        if verbose:
            console.print(f"[yellow]Wake POST failed for {host}: {exc}[/yellow]")
        return False

    return _wait_for_ssh(host, metadata, verbose, "Wake POST")


def _send_command_paths() -> list[Path]:
    return [
        DOTFILES_DIR / "common" / "bin" / "send_command",
        Path.home() / ".dotfiles" / "common" / "bin" / "send_command",
    ]


def _send_command_termux_trigger(host: str, metadata: dict, verbose: bool) -> bool:
    console = Console()
    send_command = next((path for path in _send_command_paths() if path.exists()), None)
    if not send_command:
        if verbose:
            console.print(f"[yellow]send_command helper not found for {host}[/yellow]")
        return False
    trigger_command = "termux-wake-lock && sshd && exit 0"
    try:
        result = subprocess.run(
            [str(send_command), trigger_command],
            capture_output=True,
            text=True,
            check=False,
            timeout=3,
        )
        output = f"{result.stdout or ''}\n{result.stderr or ''}"
    except subprocess.TimeoutExpired as exc:
        output = f"{exc.stdout or ''}\n{exc.stderr or ''}"
    except OSError as exc:
        if verbose:
            console.print(
                f"[yellow]send_command wake failed for {host}: {exc}[/yellow]"
            )
        return False

    if "Trigger sent" not in output:
        if verbose:
            console.print(
                f"[yellow]send_command did not report a trigger for {host}[/yellow]"
            )
        return False
    return _wait_for_ssh(host, metadata, verbose, "send_command wake")


def termux_trigger(host, verbose=False):
    """Attempt to wake up a Termux host using its configured wake method."""
    console = Console()
    metadata = get_host_metadata(host)
    method = _wake_method(host)
    if method == "http_post":
        return _http_post_termux_trigger(host, metadata, verbose)
    if method == "send_command":
        return _send_command_termux_trigger(host, metadata, verbose)
    if verbose:
        console.print(f"[yellow]No wake method configured for {host}[/yellow]")
    return False


def get_hosts() -> list[str]:
    """Get list of enabled hosts from hosts.yaml."""
    data = _load_hosts_config()
    return enabled_host_names(data)


def get_host_metadata(host: str, hosts_config: dict[str, dict] | None = None) -> dict:
    """Get metadata for a specific host from hosts.yaml."""
    data = hosts_config or _load_hosts_config()
    metadata = data.get(host, {})
    if metadata and not isinstance(metadata, dict):
        raise ValueError(f"Host metadata for {host} must be a mapping")
    return metadata or {}


def rsync_sync(host, dry_run=False, verbose=False):
    """Sync dotfiles to a remote host using rsync over SSH."""
    console = Console()
    metadata = get_host_metadata(host)
    ssh_host = metadata.get("ssh_host")
    ssh_target = _ssh_host_for(metadata)
    if not ssh_target:
        console.print(
            f"[red]Error: No SSH target defined for {host} in hosts.yaml[/red]"
        )
        return False

    dotfiles_dir = DOTFILES_DIR
    remote_path = f"{ssh_target}:~/.dotfiles"

    ssh_parts = ["ssh"]
    port = metadata.get("port")
    if not ssh_host and isinstance(port, int):
        ssh_parts.extend(["-p", str(port)])
    cmd = ["rsync", "-avz", "--delete", "-e", " ".join(ssh_parts)]
    if is_termux_host(host):
        cmd.extend(["--no-owner", "--no-group"])
    if dry_run:
        cmd.append("--dry-run")
    if verbose:
        cmd.append("--verbose")
    cmd.extend([str(dotfiles_dir) + "/", remote_path])

    if verbose or dry_run:
        console.print(f"Running: {' '.join(cmd)}")

    try:
        result = subprocess.run(cmd, check=True, capture_output=not verbose)
        if not dry_run:
            console.print(f"[green]Synced dotfiles to {host}[/green]")
        return True
    except subprocess.CalledProcessError as e:
        if is_termux_related_host(host) and _should_attempt_wake(e) and not dry_run:
            if verbose:
                console.print(
                    f"[yellow]Host {host} appears down, attempting Termux trigger...[/yellow]"
                )
            if termux_trigger(host, verbose):
                if verbose:
                    console.print(
                        f"[green]Host {host} woke up, retrying sync...[/green]"
                    )
                try:
                    result = subprocess.run(cmd, check=True, capture_output=not verbose)
                    console.print(f"[green]Synced dotfiles to {host}[/green]")
                    return True
                except subprocess.CalledProcessError as e2:
                    console.print(
                        f"[red]Error syncing to {host} after trigger: {e2}[/red]"
                    )
                    return False
            else:
                console.print(f"[red]Failed to wake Termux host {host}[/red]")
                return False
        else:
            console.print(f"[red]Error syncing to {host}: {e}[/red]")
            return False


def is_host_online(host, verbose=False):
    """Check if a host is online by testing SSH connection."""
    console = Console()
    try:
        metadata = get_host_metadata(host)
    except ValueError as exc:
        if verbose:
            console.print(f"[yellow]{exc}[/yellow]")
        return False

    test_cmd = _ssh_test_cmd(metadata)
    if not test_cmd:
        if verbose:
            console.print(f"[yellow]No SSH target for {host}, skipping[/yellow]")
        return False

    try:
        result = subprocess.run(
            test_cmd, capture_output=True, text=True, timeout=10, check=True
        )
        return result.returncode == 0
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return False


def rsync_exec(host, command, dry_run=False, verbose=False):
    """Execute a command on a remote host via SSH."""
    console = Console()
    try:
        hosts_config = _load_hosts_config()
        metadata = get_host_metadata(host, hosts_config)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        return False

    ssh_target = _ssh_host_for(metadata)
    if not ssh_target:
        console.print(
            f"[red]Error: No SSH target defined for {host} in hosts.yaml[/red]"
        )
        return False

    if is_chroot_host(metadata):
        chroot_path = metadata.get(
            "chroot_path", "/data/local/tmp/chrootubuntu/home/mike"
        )
        wrapped_command = "su -c /data/local/tmp/start.sh -c " + shlex.quote(
            f"cd {shlex.quote(chroot_path)} && {command}"
        )
    else:
        wrapped_command = command

    cmd = _ssh_command_for(metadata, wrapped_command)
    if not cmd:
        console.print(
            f"[red]Error: No SSH target defined for {host} in hosts.yaml[/red]"
        )
        return False

    if verbose or dry_run:
        console.print(f"Running on {host}: {' '.join(cmd)}")

    if dry_run:
        return True

    try:
        subprocess.run(cmd, check=True, capture_output=not verbose)
        if verbose:
            console.print(f"[green]Executed on {host}: {command}[/green]")
        return True
    except subprocess.CalledProcessError as e:
        if (
            is_termux_related_host(host)
            and _uses_wake(host)
            and _should_attempt_wake(e)
        ):
            if verbose:
                console.print(
                    f"[yellow]Host {host} appears down, attempting configured wake trigger...[/yellow]"
                )
            if termux_trigger(host, verbose):
                if verbose:
                    console.print(
                        f"[green]Host {host} woke up, retrying command...[/green]"
                    )
                try:
                    subprocess.run(cmd, check=True, capture_output=not verbose)
                    if verbose:
                        console.print(f"[green]Executed on {host}: {command}[/green]")
                    return True
                except subprocess.CalledProcessError as e2:
                    console.print(
                        f"[red]Error executing on {host} after trigger: {e2}[/red]"
                    )
                    return False
            else:
                console.print(f"[red]Failed to wake host {host}[/red]")
                return False
        console.print(f"[red]Error executing on {host}: {e}[/red]")
        return False


def _requested_rsync_hosts(args, hosts: list[str]) -> list[str]:
    if not hosts:
        raise ValidationError("No enabled hosts found in hosts.yaml")
    if args.all:
        return hosts
    if args.host:
        if args.host not in hosts:
            raise ValidationError(f"Host {args.host} not found or disabled")
        return [args.host]
    raise ValidationError("Specify --for-host or --all-hosts")


def rsync_sync_main(args):
    """Sync requested hosts and preserve partial failures in the result."""
    target_hosts = _requested_rsync_hosts(args, get_hosts())
    successes: list[str] = []
    failures: list[str] = []
    for host in target_hosts:
        if rsync_sync(host, dry_run=args.dry_run, verbose=args.verbose):
            successes.append(host)
        else:
            failures.append(host)
    if failures:
        return OperationResult.failure(
            "Rsync sync completed with failures",
            successes=successes,
            failures=failures,
        )
    return OperationResult.success("Rsync sync completed", successes=successes)


def rsync_exec_main(args):
    """Execute a command on requested hosts with a typed partial result."""
    remote_command = getattr(args, "remote_command", None)
    if not remote_command:
        raise ValidationError("Specify --command")
    target_hosts = _requested_rsync_hosts(args, get_hosts())
    successes: list[str] = []
    failures: list[str] = []
    for host in target_hosts:
        if (
            not args.dry_run
            and not is_termux_related_host(host)
            and not is_host_online(host, verbose=args.verbose)
        ):
            failures.append(f"{host}: offline")
            continue
        if rsync_exec(host, remote_command, dry_run=args.dry_run, verbose=args.verbose):
            successes.append(host)
        else:
            failures.append(host)
    if failures:
        return OperationResult.failure(
            "Rsync exec completed with failures",
            successes=successes,
            failures=failures,
        )
    return OperationResult.success("Rsync exec completed", successes=successes)
