"""
Git module for pushing and pulling the dotcli repo.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console

from . import paths as _paths
from .builder import get_host
from .cancellation import checkpoint, mark_uncertain, run_cancellable
from .errors import ValidationError
from .execution_progress import declare_plan, execute_unit
from .paths import repository_root
from .results import OperationResult
from .rsync import get_host_metadata, get_hosts, is_chroot_host, rsync_exec

# Public compatibility name retained for existing integrations.
DOTCLI_DIR = _paths.DOTCLI_DIR

DEFAULT_PUSH_MESSAGE = "dotcli update"
REMOTE_DOTCLI_BIN = "~/.local/bin/dotcli"


@dataclass(frozen=True)
class ConflictEntry:
    status: str
    path: str


UNMERGED_STATUSES = {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}
THEIRS_CHECKOUT_STATUSES = {"AU", "UA", "DU", "AA", "UU"}
THEIRS_DELETE_STATUSES = {"UD", "DD"}


def _remote_dotcli_binary_for_host(host: str) -> str:
    metadata = get_host_metadata(host)
    home = metadata.get("home")
    if isinstance(home, str) and home.strip():
        return f"{home.rstrip('/')}/.local/bin/dotcli"
    return REMOTE_DOTCLI_BIN


def _remote_dotcli_command(*args: str) -> str:
    dotcli_command = " ".join([REMOTE_DOTCLI_BIN, *(shlex.quote(arg) for arg in args)])
    return f"zsh -lc {shlex.quote(dotcli_command)}"


def _remote_dotcli_command_for_host(host: str, *args: str) -> str:
    dotcli_bin = _remote_dotcli_binary_for_host(host)
    bin_token = dotcli_bin if dotcli_bin.startswith("~/") else shlex.quote(dotcli_bin)
    dotcli_command = " ".join([bin_token, *(shlex.quote(arg) for arg in args)])
    return f"zsh -lc {shlex.quote(dotcli_command)}"


def _foreground_git(*args: str) -> list[str]:
    """Keep implicit Git maintenance outside supervised live operations.

    Git's detached automatic maintenance can outlive its successful command
    leader. Do not relax descendant ownership or rewrite repository settings;
    disable auto-maintenance for this invocation only. Explicit maintenance
    remains available to the owner outside a DotCLI transaction. Receiving
    repositories retain their independent maintenance policy.
    """
    return ["git", "-c", "maintenance.auto=false", "-c", "gc.auto=0", *args]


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
    commit_cmd = _foreground_git("commit", "-m", commit_message)
    push_cmd = _foreground_git("push")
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
            run_cancellable(
                add_cmd,
                step="git staging",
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

        diff_result = run_cancellable(
            diff_cmd,
            mutating=False,
            cwd=repo_dir,
            check=False,
            capture_output=not verbose,
        )
        if diff_result.returncode == 1:
            run_cancellable(
                commit_cmd,
                step="git commit",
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

        run_cancellable(
            push_cmd,
            step="git push",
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
        if command == push_cmd and (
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

    cmd = _foreground_git("pull")
    if verbose:
        cmd.append("--verbose")

    if dry_run:
        console.print(f"Would run: cd {repo_dir} && {' '.join(cmd)}")
        return True

    try:
        run_cancellable(
            cmd, cwd=repo_dir, check=True, capture_output=not verbose, step="git pull"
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

    cmd = ["git", "--no-optional-locks", "status", "--short"]
    if verbose:
        cmd = ["git", "--no-optional-locks", "status"]

    if dry_run:
        console.print(f"Would run: cd {repo_dir} && {' '.join(cmd)}")

    try:
        result = run_cancellable(
            cmd,
            mutating=False,
            cwd=repo_dir,
            check=True,
            capture_output=True,
            text=True,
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


def select_git_targets(action, *, selected=(), all_hosts=False):
    """Resolve CLI/Web propagation before local or remote effects are possible."""
    if action not in {"git-push", "git-pull"}:
        raise ValidationError("Unsupported Git propagation action.")
    if selected and action == "git-pull":
        raise ValidationError("Git pull propagation requires all hosts.")
    if selected:
        enabled_hosts = get_hosts()
        invalid = [host for host in selected if host not in enabled_hosts]
        if invalid:
            raise ValidationError(f"Unknown or disabled host(s): {', '.join(invalid)}")
        return list(dict.fromkeys(selected))
    if all_hosts:
        current_host = get_host()
        return list(
            dict.fromkeys(
                host
                for host in get_hosts()
                if host != current_host and not is_chroot_host(host)
            )
        )
    return []


def execute_git_plan(action, target_hosts, *, local, remote):
    """Execute an ordered plan with a single stop/continue policy for both UIs.

    The caller owns presentation; this function owns the durable boundaries.
    Remote commands are resolved before starting any unit.
    """
    if action not in {"git-push", "git-pull"}:
        raise ValidationError("Unsupported Git execution action.")
    remote_action = "pull" if action == "git-push" else "push"
    units = [
        ("remote", host, _remote_dotcli_command_for_host(host, "git", remote_action))
        for host in target_hosts
    ]
    local_unit = ("local", "local", None)
    if action == "git-push":
        units.insert(0, local_unit)
        declare_plan(("local", 1), ("remote", len(target_hosts)))
    else:
        units.append(local_unit)
        declare_plan(("remote", len(target_hosts)), ("local", 1))
    outcomes = []
    for kind, host, command in units:
        checkpoint()
        ok = execute_unit(
            kind,
            (
                local
                if kind == "local"
                else lambda host=host, command=command: remote(host, command)
            ),
        )
        outcomes.append((host, bool(ok)))
        if action == "git-push" and kind == "local" and not ok:
            break
    return outcomes


def _resolve_push_targets(args) -> list[str]:
    return select_git_targets(
        "git-push",
        selected=list(getattr(args, "hosts", []) or []),
        all_hosts=getattr(args, "all", False),
    )


def _git_main_remote(host, command, *, args, direction):
    Console().print(f"[blue]Running dotcli {direction} on {host}...[/blue]")
    return rsync_exec(host, command, dry_run=args.dry_run, verbose=args.verbose)


def git_push_main(args):
    """Run git push locally and propagate pull to requested hosts."""
    outcomes = execute_git_plan(
        "git-push",
        _resolve_push_targets(args),
        local=lambda: git_push(
            dry_run=args.dry_run,
            verbose=args.verbose,
            auto_add=getattr(args, "auto_add", False),
            message=getattr(args, "message", DEFAULT_PUSH_MESSAGE),
        ),
        remote=lambda host, command: _git_main_remote(
            host, command, args=args, direction="pull"
        ),
    )
    successes = [host for host, ok in outcomes if ok]
    failed_hosts = [host for host, ok in outcomes if not ok]
    if failed_hosts:
        if outcomes[0] == ("local", False):
            return OperationResult.failure("Git push failed", failures=("local",))
        Console().print(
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
    outcomes = execute_git_plan(
        "git-pull",
        select_git_targets("git-pull", all_hosts=getattr(args, "all", False)),
        local=lambda: git_pull(dry_run=args.dry_run, verbose=args.verbose),
        remote=lambda host, command: _git_main_remote(
            host, command, args=args, direction="push"
        ),
    )
    successes = [host for host, ok in outcomes if ok]
    failed_hosts = [host for host, ok in outcomes if not ok]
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


def _parse_conflicts(porcelain: str) -> list[ConflictEntry]:
    entries: list[ConflictEntry] = []
    for line in porcelain.splitlines():
        if len(line) < 4:
            continue
        status = line[:2]
        if status not in UNMERGED_STATUSES:
            continue
        path = line[3:]
        if " -> " in path:
            path = path.rsplit(" -> ", 1)[-1]
        entries.append(ConflictEntry(status=status, path=path))
    return entries


def _git_state(repo_dir: Path) -> str:
    git_dir = repo_dir / ".git"
    if (git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists():
        return "rebase"
    if (git_dir / "CHERRY_PICK_HEAD").exists():
        return "cherry-pick"
    if (git_dir / "REVERT_HEAD").exists():
        return "revert"
    if (git_dir / "MERGE_HEAD").exists():
        return "merge"
    return "none"


def _continue_command_for_state(state: str) -> list[str]:
    if state == "rebase":
        return _foreground_git("rebase", "--continue")
    if state == "cherry-pick":
        return _foreground_git("cherry-pick", "--continue")
    if state == "revert":
        return _foreground_git("revert", "--continue")
    return _foreground_git(
        "commit", "-m", "Resolved merge conflicts by accepting incoming changes"
    )


def _resolution_commands(entry: ConflictEntry) -> list[list[str]]:
    if entry.status in THEIRS_DELETE_STATUSES:
        return [["git", "rm", "--ignore-unmatch", "--", entry.path]]
    if entry.status in THEIRS_CHECKOUT_STATUSES:
        return [
            ["git", "checkout", "--theirs", "--", entry.path],
            ["git", "add", "--", entry.path],
        ]
    return []


def resolve_conflicts(dry_run=False, verbose=False):
    """Resolve conflicts by accepting the incoming side with state-aware continuation."""
    console = Console()
    repo_dir = repository_root(require=True)

    if not repo_dir.exists():
        console.print(f"[red]Error: DOTCLI directory {repo_dir} does not exist[/red]")
        return False

    try:
        status_result = run_cancellable(
            ["git", "--no-optional-locks", "status", "--porcelain"],
            mutating=False,
            cwd=repo_dir,
            capture_output=True,
            text=True,
            check=True,
        )
        conflicted_files = _parse_conflicts(status_result.stdout)
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error checking git status: {e}[/red]")
        return False

    if not conflicted_files:
        console.print("[green]No merge conflicts found[/green]")
        return True

    state = _git_state(repo_dir)
    if dry_run:
        descriptions = ", ".join(
            f"{entry.status} {entry.path}" for entry in conflicted_files
        )
        console.print(
            f"Would resolve conflicts by accepting incoming changes during {state}: {descriptions}"
        )
        return True

    env = dict(os.environ)
    env.setdefault("GIT_EDITOR", "true")
    for entry in conflicted_files:
        commands = _resolution_commands(entry)
        if not commands:
            console.print(
                f"[red]Unsupported conflict status {entry.status} for {entry.path}[/red]"
            )
            return False
        for command in commands:
            try:
                run_cancellable(
                    command,
                    step="conflict resolution step",
                    cwd=repo_dir,
                    check=True,
                    capture_output=not verbose,
                )
                # A half-resolved Git index requires explicit reconciliation
                # if cancellation prevents the continuation step.
                mark_uncertain()
                if verbose:
                    console.print(f"[blue]Ran {' '.join(command)}[/blue]")
            except subprocess.CalledProcessError as e:
                console.print(
                    f"[red]Error resolving {entry.status} conflict in {entry.path}: {e}[/red]"
                )
                return False

    try:
        continue_cmd = _continue_command_for_state(state)
        run_cancellable(
            continue_cmd,
            step="git continuation",
            cwd=repo_dir,
            check=True,
            capture_output=not verbose,
            env=env,
        )
        console.print(
            f"[green]Git conflicts resolved and {state} continuation completed[/green]"
        )
        return True
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Error completing conflict resolution: {e}[/red]")
        return False


def resolve_conflicts_main(args):
    """Run conflict resolution with a typed result."""
    declare_plan(("local", 1))
    if execute_unit(
        "local", lambda: resolve_conflicts(dry_run=args.dry_run, verbose=args.verbose)
    ):
        return OperationResult.success(
            "Git conflict resolution completed", successes=("local",)
        )
    return OperationResult.failure(
        "Git conflict resolution failed", failures=("local",)
    )
