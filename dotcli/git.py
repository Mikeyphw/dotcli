#!/usr/bin/env python3
"""
Git module for pushing and pulling the dotcli repo.
"""

import subprocess
import sys
from pathlib import Path
from .paths import DOTCLI_DIR
from .rsync import rsync_exec, is_chroot_host, get_hosts
from .builder import get_host
from rich.console import Console


def git_push(dry_run=False, verbose=False, auto_add=False):
    """Push changes to the remote git repository."""
    console = Console()
    repo_dir = DOTCLI_DIR

    if not repo_dir.exists():
        console.print(f"[red]Error: DOTCLI directory {repo_dir} does not exist[/red]")
        return False

    if auto_add:
        # Auto-add all untracked and modified files
        if dry_run:
            console.print(f"Would run: cd {repo_dir} && git add .")
        else:
            try:
                add_result = subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=not verbose)
                if verbose:
                    console.print("[blue]Added all files to staging area[/blue]")
            except subprocess.CalledProcessError as e:
                console.print(f"[red]Error adding files: {e}[/red]")
                return False

    cmd = ["git", "push"]
    if verbose:
        cmd.append("--verbose")

    if dry_run:
        console.print(f"Would run: cd {repo_dir} && {' '.join(cmd)}")
        return True

    try:
        result = subprocess.run(cmd, cwd=repo_dir, check=True, capture_output=not verbose)
        console.print("[green]Pushed changes to remote repository[/green]")
        return True
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error pushing: {e}[/red]")
        error_details = " ".join(
            str(part)
            for part in (
                e.stderr,
                e.stdout,
                e.output,
                str(e),
            )
            if part
        )
        if "non-fast-forward" in error_details or "Updates were rejected" in error_details:
            console.print("[yellow]Push failed due to conflicts. You may need to pull first.[/yellow]")
        return False


def git_pull(dry_run=False, verbose=False):
    """Pull changes from the remote git repository."""
    console = Console()
    repo_dir = DOTCLI_DIR

    if not repo_dir.exists():
        console.print(f"[red]Error: DOTCLI directory {repo_dir} does not exist[/red]")
        return False

    cmd = ["git", "pull"]
    if verbose:
        cmd.append("--verbose")

    if dry_run:
        console.print(f"Would run: cd {repo_dir} && {' '.join(cmd)}")
        return True

    try:
        result = subprocess.run(cmd, cwd=repo_dir, check=True, capture_output=not verbose)
        console.print("[green]Pulled changes from remote repository[/green]")
        return True
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error pulling: {e}[/red]")
        return False


def git_status(dry_run=False, verbose=False):
    """Show local git status for the dotcli repo."""
    console = Console()
    repo_dir = DOTCLI_DIR

    if not repo_dir.exists():
        console.print(f"[red]Error: DOTCLI directory {repo_dir} does not exist[/red]")
        return False

    cmd = ["git", "status", "--short"]
    if verbose:
        cmd = ["git", "status"]

    if dry_run:
        console.print(f"Would run: cd {repo_dir} && {' '.join(cmd)}")
        return True

    try:
        result = subprocess.run(cmd, cwd=repo_dir, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error checking git status: {e}[/red]")
        return False

    output = result.stdout.strip()
    if output:
        console.print(output)
    else:
        console.print("[green]Working tree clean[/green]")
    return True


def git_push_main(args):
    """Main function for git push subcommand."""
    success = git_push(dry_run=args.dry_run, verbose=args.verbose, auto_add=getattr(args, 'auto_add', False))
    if not success and not args.dry_run:
        sys.exit(1)

    if getattr(args, 'all', False) and success:
        console = Console()
        current_host = get_host()
        hosts = get_hosts()
        other_hosts = [h for h in hosts if h != current_host and not is_chroot_host(h)]
        for host in other_hosts:
            console.print(f"[blue]Running dotcli pull on {host}...[/blue]")
            rsync_exec(host, "dotcli git pull", dry_run=args.dry_run, verbose=args.verbose)


def git_pull_main(args):
    """Main function for git pull subcommand."""
    if getattr(args, 'all', False):
        console = Console()
        current_host = get_host()
        hosts = get_hosts()
        other_hosts = [h for h in hosts if h != current_host and not is_chroot_host(h)]
        for host in other_hosts:
            console.print(f"[blue]Running dotcli push on {host}...[/blue]")
            rsync_exec(host, "dotcli git push", dry_run=args.dry_run, verbose=args.verbose)

    success = git_pull(dry_run=args.dry_run, verbose=args.verbose)
    if not success and not args.dry_run:
        sys.exit(1)


def git_status_main(args):
    """Main function for git status subcommand."""
    success = git_status(dry_run=args.dry_run, verbose=args.verbose)
    if not success and not args.dry_run:
        sys.exit(1)


def resolve_conflicts(dry_run=False, verbose=False):
    """Resolve merge conflicts by accepting incoming changes."""
    console = Console()
    repo_dir = DOTCLI_DIR

    if not repo_dir.exists():
        console.print(f"[red]Error: DOTCLI directory {repo_dir} does not exist[/red]")
        return False

    # Check for conflicted files
    try:
        status_result = subprocess.run(["git", "status", "--porcelain"], cwd=repo_dir, capture_output=True, text=True, check=True)
        conflicted_files = [line[3:] for line in status_result.stdout.splitlines() if line.startswith('UU ')]
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error checking git status: {e}[/red]")
        return False

    if not conflicted_files:
        console.print("[green]No merge conflicts found[/green]")
        return True

    if dry_run:
        console.print(f"Would resolve conflicts in: {', '.join(conflicted_files)}")
        return True

    # Resolve conflicts by accepting incoming changes
    for file in conflicted_files:
        try:
            subprocess.run(["git", "checkout", "--theirs", file], cwd=repo_dir, check=True, capture_output=not verbose)
            subprocess.run(["git", "add", file], cwd=repo_dir, check=True, capture_output=not verbose)
            if verbose:
                console.print(f"[blue]Resolved conflict in {file} by accepting incoming changes[/blue]")
        except subprocess.CalledProcessError as e:
            console.print(f"[red]Error resolving conflict in {file}: {e}[/red]")
            return False

    # Commit the resolved conflicts
    try:
        subprocess.run(["git", "commit", "-m", "Resolved merge conflicts by accepting incoming changes"], cwd=repo_dir, check=True, capture_output=not verbose)
        console.print("[green]Merge conflicts resolved and committed[/green]")
        return True
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error committing resolved conflicts: {e}[/red]")
        return False


def resolve_conflicts_main(args):
    """Main function for git resolve subcommand."""
    success = resolve_conflicts(dry_run=args.dry_run, verbose=args.verbose)
    if not success and not args.dry_run:
        sys.exit(1)
