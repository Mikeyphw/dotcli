#!/usr/bin/env python3
"""
Rsync module for syncing dotfiles and executing commands on remote hosts via SSH.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from .paths import DOTFILES_DIR, DOTCLI_DIR, hosts_json
from rich.console import Console


def is_termux_host(host):
    """Check if the host is a Termux host."""
    return host == "termux"


def is_chroot_host(host):
    """Check if the host is a chroot host."""
    return "chroot" in host


def is_termux_related_host(host):
    """Check if the host is Termux-related (Termux or chroot)."""
    return is_termux_host(host) or is_chroot_host(host)


def termux_trigger(host, verbose=False):
    """Attempt to wake up a Termux host using send_command."""
    console = Console()
    metadata = get_host_metadata(host)
    ssh_host = metadata.get("ssh_host")
    if not ssh_host:
        if verbose:
            console.print(f"[yellow]No SSH host for {host}, skipping trigger[/yellow]")
        return False

    # Path to send_command script
    send_command_path = DOTFILES_DIR / "common" / "bin" / "send_command"
    if not send_command_path.exists():
        if verbose:
            console.print(f"[yellow]send_command script not found at {send_command_path}, skipping trigger[/yellow]")
        return False

    # Run send_command with timeout
    cmd = [str(send_command_path), "termux-wake-lock && sshd && exit 0"]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
        if "Trigger sent" in result.stdout:
            if verbose:
                console.print(f"[blue]Trigger sent for {host}, waiting for SSH to become available[/blue]")
            # Wait up to 30 seconds for SSH to work
            for _ in range(30):
                time.sleep(1)
                # Test SSH connection
                test_cmd = ["ssh", "-o", "ConnectTimeout=2", "-o", "BatchMode=yes", ssh_host, "date"]
                try:
                    subprocess.run(test_cmd, capture_output=True, check=True, timeout=5)
                    if verbose:
                        console.print(f"[green]SSH connection to {host} restored[/green]")
                    return True
                except subprocess.CalledProcessError:
                    continue
            if verbose:
                console.print(f"[red]SSH connection to {host} not restored after trigger[/red]")
            return False
        else:
            if verbose:
                console.print(f"[yellow]Trigger not sent for {host}[/yellow]")
            return False
    except subprocess.TimeoutExpired:
        if verbose:
            console.print(f"[yellow]send_command timed out for {host}[/yellow]")
        return False
    except subprocess.CalledProcessError as e:
        if verbose:
            console.print(f"[red]Error running send_command for {host}: {e}[/red]")
        return False


def get_hosts():
    """Get list of enabled hosts from hosts.json."""
    hosts_json_path = hosts_json()
    if hosts_json_path.exists():
        try:
            with open(hosts_json_path, "r") as f:
                data = json.load(f)
                enabled_hosts = [host for host, metadata in data.items() if metadata.get("enabled", True)]
                return enabled_hosts
        except json.JSONDecodeError:
            pass
    return []


def get_host_metadata(host):
    """Get metadata for a specific host from hosts.json."""
    hosts_json_path = hosts_json()
    if hosts_json_path.exists():
        try:
            with open(hosts_json_path, "r") as f:
                data = json.load(f)
                return data.get(host, {})
        except json.JSONDecodeError:
            pass
    return {}


def rsync_sync(host, dry_run=False, verbose=False):
    """Sync dotfiles to a remote host using rsync over SSH."""
    console = Console()
    metadata = get_host_metadata(host)
    ssh_host = metadata.get("ssh_host")
    if not ssh_host:
        console.print(f"[red]Error: No SSH host defined for {host} in hosts.json[/red]")
        return False

    dotfiles_dir = DOTFILES_DIR
    remote_path = f"{ssh_host}:~/.dotfiles"

    cmd = ["rsync", "-avz", "--delete", "-e", "ssh"]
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
        if is_termux_related_host(host) and not dry_run:
            if verbose:
                console.print(f"[yellow]Host {host} appears down, attempting Termux trigger...[/yellow]")
            if termux_trigger(host, verbose):
                if verbose:
                    console.print(f"[green]Host {host} woke up, retrying sync...[/green]")
                try:
                    result = subprocess.run(cmd, check=True, capture_output=not verbose)
                    console.print(f"[green]Synced dotfiles to {host}[/green]")
                    return True
                except subprocess.CalledProcessError as e2:
                    console.print(f"[red]Error syncing to {host} after trigger: {e2}[/red]")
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
    metadata = get_host_metadata(host)
    ssh_host = metadata.get("ssh_host")
    if not ssh_host:
        if verbose:
            console.print(f"[yellow]No SSH host for {host}, skipping[/yellow]")
        return False

    # Test SSH connection with a simple command
    test_cmd = ["ssh", "-o", "ConnectTimeout=5", "-o", "BatchMode=yes", ssh_host, "echo 'online'"]
    try:
        result = subprocess.run(test_cmd, capture_output=True, text=True, timeout=10, check=True)
        return result.stdout.strip() == "online"
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return False


def rsync_exec(host, command, dry_run=False, verbose=False):
    """Execute a command on a remote host via SSH."""
    console = Console()
    metadata = get_host_metadata(host)
    ssh_host = metadata.get("ssh_host")
    if not ssh_host:
        console.print(f"[red]Error: No SSH host defined for {host} in hosts.json[/red]")
        return False

    # Wrap command for chroot hosts
    if is_chroot_host(host):
        chroot_path = metadata.get("chroot_path", "/data/local/tmp/chrootubuntu/home/mike")
        wrapped_command = f"su -c /data/local/tmp/start.sh -c 'cd {chroot_path} && {command}'"
    else:
        wrapped_command = command

    cmd = ["ssh", ssh_host, wrapped_command]

    if verbose or dry_run:
        console.print(f"Running on {host}: {' '.join(cmd)}")

    if dry_run:
        return True

    try:
        result = subprocess.run(cmd, check=True, capture_output=not verbose)
        if verbose:
            console.print(f"[green]Executed on {host}: {command}[/green]")
        return True
    except subprocess.CalledProcessError as e:
        if is_termux_related_host(host):
            if verbose:
                console.print(f"[yellow]Host {host} appears down, attempting Termux trigger...[/yellow]")
            if termux_trigger(host, verbose):
                if verbose:
                    console.print(f"[green]Host {host} woke up, retrying command...[/green]")
                try:
                    result = subprocess.run(cmd, check=True, capture_output=not verbose)
                    if verbose:
                        console.print(f"[green]Executed on {host}: {command}[/green]")
                    return True
                except subprocess.CalledProcessError as e2:
                    console.print(f"[red]Error executing on {host} after trigger: {e2}[/red]")
                    return False
            else:
                console.print(f"[red]Failed to wake Termux host {host}[/red]")
                return False
        else:
            console.print(f"[red]Error executing on {host}: {e}[/red]")
            return False


def rsync_sync_main(args):
    """Main function for rsync sync subcommand."""
    console = Console()
    hosts = get_hosts()
    if not hosts:
        console.print("[red]No hosts found in hosts.json[/red]")
        return

    if args.all:
        target_hosts = hosts
    elif args.host:
        if args.host not in hosts:
            console.print(f"[red]Host {args.host} not found in hosts.json[/red]")
            return
        target_hosts = [args.host]
    else:
        console.print("[red]Specify --host or --all[/red]")
        return

    for host in target_hosts:
        success = rsync_sync(host, dry_run=args.dry_run, verbose=args.verbose)
        if not success and not args.dry_run:
            break


def rsync_exec_main(args):
    """Main function for rsync exec subcommand."""
    console = Console()
    hosts = get_hosts()
    if not hosts:
        console.print("[red]No hosts found in hosts.json[/red]")
        return

    if not args.command:
        console.print("[red]Specify --command[/red]")
        return

    if args.all:
        target_hosts = hosts
    elif args.host:
        if args.host not in hosts:
            console.print(f"[red]Host {args.host} not found in hosts.json[/red]")
            return
        target_hosts = [args.host]
    else:
        console.print("[red]Specify --host or --all[/red]")
        return

    for host in target_hosts:
        # Skip non-online hosts except termux-related hosts (which have trigger logic)
        if not is_termux_related_host(host) and not is_host_online(host, verbose=args.verbose):
            if args.verbose:
                console.print(f"[yellow]Skipping offline host {host}[/yellow]")
            continue
        success = rsync_exec(host, args.command, dry_run=args.dry_run, verbose=args.verbose)
        if not success and not args.dry_run:
            break
