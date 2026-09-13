#!/usr/bin/env python3
"""
Git module for pushing and pulling the dotcli repo.
"""

import subprocess
import shlex
from pathlib import Path
from .paths import DOTCLI_DIR, repository_root
from .rsync import rsync_exec, is_chroot_host, get_hosts
from .builder import get_host
from rich.console import Console

from .errors import ValidationError
from .results import OperationResult

DEFAULT_PUSH_MESSAGE = "dotcli update"
REMOTE_DOTCLI_BIN = "~/.local/bin/dotcli"


def _remote_dotcli_command(*args: str) -> str:
    dotcli_command = " ".join([REMOTE_DOTCLI_BIN, *(shlex.quote(arg) for arg in args)])
    return f"zsh -lc {shlex.quote(dotcli_command)}"


def git_push(
    dry_run=False, verbose=False, auto_add=False, message=DEFAULT_PUSH_MESSAGE
):
    """Commit staged changes and push the dotcli repository.

    ``auto_add`` is intentionally opt-in.  Without it, dotcli must never stage
    unstaged or untracked working-tree changes before pushing; callers that want
    the legacy "publish everything" behavior must pass ``auto_add=True``.
    """
    console = Console()
    repo_dir = repository_root(require=True)

    if not repo_dir.exists():
        console.print(f"[red]Error: DOTCLI directory {repo_dir} does not exist[/red]")
        return False

    commit_message = (
        str(message or DEFAULT_PUSH_MESSAGE).strip() or DEFAULT_PUSH_MESSAGE
    )
    add_cmd = ["git", "add", "-A"]
    diff_cmd = ["git", "diff", "--cached", "--quiet", "--exit-code"]
    commit_cmd = ["git", "commit", "-m", commit_message]
    push_cmd = ["git", "push"]
    if verbose:
        push_cmd.append("--verbose")

    if dry_run:
        if auto_add:
            console.print(f"Would run: cd {repo_dir} && {' '.join(add_cmd)}")
        else:
            console.print(
                "Would not stage unstaged or untracked files; use --auto-add to run: "
                f"cd {repo_dir} && {' '.join(add_cmd)}"
            )
        console.print(
            "Would commit already-staged changes only if the index differs from HEAD: "
            f"{' '.join(commit_cmd)}"
        )
        console.print(f"Would run: cd {repo_dir} && {' '.join(push_cmd)}")
        return True

    try:
        if auto_add:
            subprocess.run(
                add_cmd,
                cwd=repo_dir,
                check=True,
                capture_output=not verbose,
            )
            if verbose:
                console.print("[blue]Added all files to staging area[/blue]")
        elif verbose:
            console.print(
                "[blue]Leaving unstaged and untracked files untouched; "
                "--auto-add was not set[/blue]"
            )

        diff_result = subprocess.run(
            diff_cmd,
            cwd=repo_dir,
            check=False,
            capture_output=not verbose,
        )
        if diff_result.returncode == 1:
            subprocess.run(
                commit_cmd,
                cwd=repo_dir,
                check=True,
                capture_output=not verbose,
            )
            if verbose:
                console.print(f"[blue]Committed changes: {commit_message}[/blue]")
        elif diff_result.returncode != 0:
            console.print(
                "[red]Error determining whether staged changes require a commit[/red]"
            )
            return False

        subprocess.run(
            push_cmd,
            cwd=repo_dir,
            check=True,
            capture_output=not verbose,
        )
    except subprocess.CalledProcessError as e:
        command = [str(part) for part in (e.cmd or [])]
        console.print(f"[red]Error running {' '.join(command)}: {e}[/red]")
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
        if command[:2] == ["git", "push"] and (
            "non-fast-forward" in error_details
            or "Updates were rejected" in error_details
        ):
            console.print(
                "[yellow]Push failed due to conflicts. You may need to pull first.[/yellow]"
            )
        return False

    console.print("[green]Pushed changes to remote repository[/green]")
    return True


def git_pull(dry_run=False, verbose=False):
    """Pull changes from the remote git repository."""
    console = Console()
    repo_dir = repository_root(require=True)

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
        result = subprocess.run(
            cmd, cwd=repo_dir, check=True, capture_output=not verbose
        )
        console.print("[green]Pulled changes from remote repository[/green]")
        return True
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error pulling: {e}[/red]")
        return False


def git_status(dry_run=False, verbose=False):
    """Show local git status for the dotcli repo."""
    console = Console()
    repo_dir = repository_root(require=True)

    if not repo_dir.exists():
        console.print(f"[red]Error: DOTCLI directory {repo_dir} does not exist[/red]")
        return False

    cmd = ["git", "status", "--short"]
    if verbose:
        cmd = ["git", "status"]

    if dry_run:
        console.print(f"Would run: cd {repo_dir} && {' '.join(cmd)}")

    try:
        result = subprocess.run(
            cmd, cwd=repo_dir, check=True, capture_output=True, text=True
        )
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error checking git status: {e}[/red]")
        return False

    output = result.stdout.strip()
    if output:
        console.print(output)
    else:
        console.print("[green]Working tree clean[/green]")
    return True


def _resolve_push_targets(args) -> list[str]:
    selected_hosts = list(getattr(args, "hosts", []) or [])
    if selected_hosts:
        enabled_hosts = get_hosts()
        invalid = [host for host in selected_hosts if host not in enabled_hosts]
        if invalid:
            raise ValueError(f"Unknown or disabled host(s): {', '.join(invalid)}")
        return selected_hosts
    if getattr(args, "all", False):
        current_host = get_host()
        hosts = get_hosts()
        return [h for h in hosts if h != current_host and not is_chroot_host(h)]
    return []


def git_push_main(args):
    """Run git push locally and propagate pull to requested hosts."""
    try:
        target_hosts = _resolve_push_targets(args)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    success = git_push(
        dry_run=args.dry_run,
        verbose=args.verbose,
        auto_add=getattr(args, "auto_add", False),
        message=getattr(args, "message", DEFAULT_PUSH_MESSAGE),
    )
    if not success:
        return OperationResult.failure("Git push failed", failures=("local",))

    successes = ["local"]
    failed_hosts: list[str] = []
    if target_hosts:
        console = Console()
        for host in target_hosts:
            console.print(f"[blue]Running dotcli pull on {host}...[/blue]")
            if rsync_exec(
                host,
                _remote_dotcli_command("git", "pull"),
                dry_run=args.dry_run,
                verbose=args.verbose,
            ):
                successes.append(host)
            else:
                failed_hosts.append(host)
        if failed_hosts:
            console.print(
                f"[yellow]Remote pull failed on: {', '.join(failed_hosts)}[/yellow]"
            )
            return OperationResult.failure(
                "Git push completed with remote propagation failures",
                successes=successes,
                failures=failed_hosts,
            )
    return OperationResult.success("Git push completed", successes=successes)


def git_pull_main(args):
    """Run requested remote pushes and then pull locally."""
    successes: list[str] = []
    failed_hosts: list[str] = []
    if getattr(args, "all", False):
        console = Console()
        current_host = get_host()
        hosts = get_hosts()
        other_hosts = [h for h in hosts if h != current_host and not is_chroot_host(h)]
        for host in other_hosts:
            console.print(f"[blue]Running dotcli push on {host}...[/blue]")
            if rsync_exec(
                host,
                _remote_dotcli_command("git", "push"),
                dry_run=args.dry_run,
                verbose=args.verbose,
            ):
                successes.append(host)
            else:
                failed_hosts.append(host)

    success = git_pull(dry_run=args.dry_run, verbose=args.verbose)
    if success:
        successes.append("local")
    else:
        failed_hosts.append("local")

    if failed_hosts:
        return OperationResult.failure(
            "Git pull completed with failures",
            successes=successes,
            failures=failed_hosts,
        )
    return OperationResult.success("Git pull completed", successes=successes)


def git_status_main(args):
    """Run git status with a typed result."""
    if git_status(dry_run=args.dry_run, verbose=args.verbose):
        return OperationResult.success("Git status completed", successes=("local",))
    return OperationResult.failure("Git status failed", failures=("local",))



def resolve_conflicts(dry_run=False, verbose=False):
    """Resolve merge conflicts by accepting incoming changes."""
    console = Console()
    repo_dir = repository_root(require=True)

    if not repo_dir.exists():
        console.print(f"[red]Error: DOTCLI directory {repo_dir} does not exist[/red]")
        return False

    # Check for conflicted files
    try:
        status_result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            check=True,
        )
        unmerged_statuses = {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}
        conflicted_files = [
            line[3:]
            for line in status_result.stdout.splitlines()
            if len(line) >= 4 and line[:2] in unmerged_statuses
        ]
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
            subprocess.run(
                ["git", "checkout", "--theirs", file],
                cwd=repo_dir,
                check=True,
                capture_output=not verbose,
            )
            subprocess.run(
                ["git", "add", file],
                cwd=repo_dir,
                check=True,
                capture_output=not verbose,
            )
            if verbose:
                console.print(
                    f"[blue]Resolved conflict in {file} by accepting incoming changes[/blue]"
                )
        except subprocess.CalledProcessError as e:
            console.print(f"[red]Error resolving conflict in {file}: {e}[/red]")
            return False

    # Commit the resolved conflicts
    try:
        subprocess.run(
            [
                "git",
                "commit",
                "-m",
                "Resolved merge conflicts by accepting incoming changes",
            ],
            cwd=repo_dir,
            check=True,
            capture_output=not verbose,
        )
        console.print("[green]Merge conflicts resolved and committed[/green]")
        return True
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error committing resolved conflicts: {e}[/red]")
        return False


def resolve_conflicts_main(args):
    """Run conflict resolution with a typed result."""
    if resolve_conflicts(dry_run=args.dry_run, verbose=args.verbose):
        return OperationResult.success(
            "Git conflict resolution completed", successes=("local",)
        )
    return OperationResult.failure(
        "Git conflict resolution failed", failures=("local",)
    )
