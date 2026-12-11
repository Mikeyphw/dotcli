"""
Git module for pushing and pulling the dotcli repo.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from rich.console import Console

from . import paths as _paths
from .builder import get_host
from .cancellation import mark_uncertain, run_cancellable
from .errors import ValidationError
from .execution_progress import declare_plan, execute_unit
from .paths import repository_root
from .results import OperationResult
from .rsync import (
    execute_host_batch,
    get_host_metadata,
    get_hosts,
    is_chroot_host,
    prepare_host_batch,
    rsync_exec,
)

# Public compatibility name retained for existing integrations.
DOTCLI_DIR = _paths.DOTCLI_DIR

DEFAULT_PUSH_MESSAGE = "dotcli update"
REMOTE_DOTCLI_BIN = "~/.local/bin/dotcli"


@dataclass(frozen=True)
class ConflictEntry:
    status: str
    path: str


UNMERGED_STATUSES = {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}
THEIRS_CHECKOUT_STATUSES = {"UA", "DU", "AA", "UU"}
THEIRS_DELETE_STATUSES = {"AU", "UD", "DD"}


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


@dataclass(frozen=True)
class GitContext:
    branch: str
    head: str
    git_dir: Path


# These variables redirect repository/index/object writes away from the
# managed worktree. Never silently discard them or act on their targets.
_ROUTING_ENV = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_QUARANTINE_PATH",
    "GIT_SHALLOW_FILE",
    "GIT_GRAFT_FILE",
    "GIT_CONFIG",
)


def _git_read(repo: Path, *args: str, allow_missing=False) -> bytes | None:
    result = run_cancellable(
        ["git", "--no-optional-locks", *args],
        cwd=repo,
        mutating=False,
        check=False,
        capture_output=True,
    )
    if allow_missing and result.returncode == 1:
        return None
    if result.returncode != 0:
        raise ValidationError("Git preflight could not establish repository state.")
    if not isinstance(result.stdout, bytes):
        raise ValidationError("Git preflight returned invalid output.")
    return result.stdout


def _git_line(repo: Path, *args: str) -> str:
    raw = _git_read(repo, *args)
    if raw is None or not raw.endswith(b"\n") or b"\n" in raw[:-1]:
        raise ValidationError("Git preflight returned ambiguous output.")
    return os.fsdecode(raw[:-1])


def _config_values(repo: Path, key: str) -> list[str]:
    raw = _git_read(repo, "config", "--null", "--get-all", key, allow_missing=True)
    if raw is None:
        return []
    if not raw.endswith(b"\0"):
        raise ValidationError("Git configuration could not be read safely.")
    return [os.fsdecode(value) for value in raw[:-1].split(b"\0")]


def _config_one(repo: Path, key: str, default: str | None = None) -> str | None:
    values = _config_values(repo, key)
    if len(values) > 1:
        raise ValidationError("Ambiguous Git configuration; review the branch routing.")
    return values[0] if values else default


def _verified_git_dir(repo: Path) -> Path:
    if any(os.environ.get(key) for key in _ROUTING_ENV):
        raise ValidationError(
            "Git repository-routing environment overrides are not supported."
        )
    root = Path(_git_line(repo, "rev-parse", "--show-toplevel"))
    if root.resolve() != repo.resolve():
        raise ValidationError("Managed directory is not the root of this Git worktree.")
    return Path(_git_line(repo, "rev-parse", "--absolute-git-dir"))


def _state_in_git_dir(git_dir: Path) -> str:
    if (git_dir / "rebase-merge").exists():
        return "rebase"
    if (git_dir / "rebase-apply").exists():
        return "rebase" if (git_dir / "rebase-apply" / "rebasing").exists() else "other"
    if (git_dir / "CHERRY_PICK_HEAD").exists():
        return "cherry-pick"
    if (git_dir / "REVERT_HEAD").exists():
        return "revert"
    if (git_dir / "MERGE_HEAD").exists():
        return "merge"
    if (git_dir / "sequencer").exists() or (git_dir / "BISECT_START").exists():
        return "other"
    return "none"


def _mutation_context(repo: Path) -> GitContext:
    git_dir = _verified_git_dir(repo)
    if _state_in_git_dir(git_dir) != "none":
        raise ValidationError(
            "Git operation already in progress; resolve it before push/pull."
        )
    branch = _git_line(repo, "symbolic-ref", "--quiet", "HEAD")
    if not branch.startswith("refs/heads/"):
        raise ValidationError("Git push/pull requires a named local branch.")
    head = _git_line(repo, "rev-parse", "--verify", "HEAD^{commit}")
    if len(head) not in (40, 64) or any(c not in "0123456789abcdef" for c in head):
        raise ValidationError("Git HEAD identity is invalid.")
    if _git_read(repo, "ls-files", "--unmerged", "-z"):
        raise ValidationError("Git index has unresolved conflicts.")
    return GitContext(branch, head, git_dir)


def _named_remote(repo: Path, remote: str | None) -> str:
    names = os.fsdecode(_git_read(repo, "remote") or b"").splitlines()
    if not remote or remote.startswith("-") or remote not in names:
        raise ValidationError("A configured named Git remote is required.")
    return remote


def _branch_ref(repo: Path, ref: str | None) -> str:
    if not ref or not ref.startswith("refs/heads/"):
        raise ValidationError("Git destination must be one branch ref.")
    _git_read(repo, "check-ref-format", ref)
    return ref


@dataclass(frozen=True)
class GitTarget:
    remote: str
    ref: str
    # Never expose credential-bearing transport configuration in diagnostics.
    url: bytes = field(repr=False)


def _target_url(repo: Path, remote: str, *, push: bool) -> bytes:
    flags = ("--push", "--all") if push else ("--all",)
    raw = _git_read(repo, "remote", "get-url", *flags, remote)
    if (
        not raw
        or len(raw) <= 1
        or not raw.endswith(b"\n")
        or b"\n" in raw[:-1]
        or b"\r" in raw
        or b"\0" in raw
    ):
        raise ValidationError("DotCLI requires exactly one destination URL.")
    return raw[:-1]


def _push_target(repo: Path, context: GitContext) -> GitTarget:
    name = context.branch.removeprefix("refs/heads/")
    upstream = _config_one(repo, f"branch.{name}.remote")
    remote = (
        _config_one(repo, f"branch.{name}.pushRemote")
        or _config_one(repo, "remote.pushDefault")
        or upstream
    )
    if remote is None:
        names = os.fsdecode(_git_read(repo, "remote") or b"").splitlines()
        remote = names[0] if len(names) == 1 else "origin"
    remote = _named_remote(repo, remote)
    if _config_values(repo, f"remote.{remote}.push"):
        raise ValidationError(
            "Custom push refspecs require an explicit manual Git push."
        )
    mirror = _git_read(
        repo,
        "config",
        "--type=bool",
        "--get",
        f"remote.{remote}.mirror",
        allow_missing=True,
    )
    if mirror is not None and mirror != b"false\n":
        raise ValidationError("Mirror pushes are not supported by DotCLI.")
    url = _target_url(repo, remote, push=True)
    mode = _config_one(repo, "push.default", "simple")
    if mode not in {"simple", "current", "upstream", "tracking"}:
        raise ValidationError(
            "Push policy must select a single branch; matching/nothing is refused."
        )
    target = context.branch
    if mode in {"upstream", "tracking"} or (mode == "simple" and remote == upstream):
        if remote != upstream:
            raise ValidationError(
                "Upstream push policy conflicts with the push remote."
            )
        target = _branch_ref(repo, _config_one(repo, f"branch.{name}.merge"))
        if mode == "simple" and target != context.branch:
            raise ValidationError(
                "Simple push requires matching local and upstream branch names."
            )
    elif mode == "simple" and upstream is None:
        raise ValidationError(
            "Configure a branch upstream or explicitly use push.default=current."
        )
    return GitTarget(remote, _branch_ref(repo, target), url)


def _pull_target(repo: Path, context: GitContext) -> GitTarget:
    name = context.branch.removeprefix("refs/heads/")
    remote = _named_remote(repo, _config_one(repo, f"branch.{name}.remote"))
    ref = _branch_ref(repo, _config_one(repo, f"branch.{name}.merge"))
    # Fetch must not use config to write local branches, tags, or a different
    # remote's namespace. Negative refspecs and source-only mappings are safe.
    for spec in _config_values(repo, f"remote.{remote}.fetch"):
        spec = spec.removeprefix("+")
        if ":" in spec:
            _, destination = spec.split(":", 1)
            if destination and not destination.startswith(f"refs/remotes/{remote}/"):
                raise ValidationError(
                    "Fetch refspec writes outside its remote-tracking namespace."
                )
    return GitTarget(remote, ref, _target_url(repo, remote, push=False))


def _assert_context(
    repo: Path, before: GitContext, *, committed: bool = False
) -> GitContext:
    now = _mutation_context(repo)
    if now.branch != before.branch or now.git_dir != before.git_dir:
        raise ValidationError("Git worktree or branch changed during the operation.")
    if committed:
        if _git_line(repo, "rev-list", "--parents", "-n", "1", now.head).split() != [
            now.head,
            before.head,
        ]:
            raise ValidationError("Git commit is not based on the reviewed HEAD.")
    elif now.head != before.head:
        raise ValidationError("Git HEAD changed during the operation.")
    return now


def _push_command(remote: str, ref: str, head: str) -> list[str]:
    return _foreground_git(
        "push",
        "--no-force",
        "--no-mirror",
        "--no-follow-tags",
        "--recurse-submodules=check",
        "--",
        remote,
        f"{head}:{ref}",
    )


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
        console.print(
            f"Would run: cd {repo_dir} && {' '.join(push_cmd)} (one reviewed branch and exact commit only)"
        )
        return True

    try:
        before = _mutation_context(repo_dir)
        target = _push_target(repo_dir, before)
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

        _assert_context(repo_dir, before)
        diff_result = run_cancellable(
            diff_cmd,
            mutating=False,
            cwd=repo_dir,
            check=False,
            capture_output=not verbose,
        )
        committed = diff_result.returncode == 1
        if committed:
            _assert_context(repo_dir, before)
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

        now = _assert_context(repo_dir, before, committed=committed)
        if _push_target(repo_dir, now) != target:
            raise ValidationError("Git push target changed during the operation.")
        push_cmd = _push_command(target.remote, target.ref, now.head)
        if verbose:
            push_cmd.insert(6, "--verbose")
        run_cancellable(
            push_cmd,
            step="git push",
            cwd=repo_dir,
            check=True,
            capture_output=not verbose,
        )
    except ValidationError as exc:
        console.print(f"[red]Git push refused: {exc}[/red]")
        return False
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

    cmd = _foreground_git(
        "pull",
        "--ff-only",
        "--no-rebase",
        "--no-autostash",
        "--no-recurse-submodules",
        "--no-tags",
        "--no-prune",
        "--no-squash",
    )
    if verbose:
        cmd.append("--verbose")

    if dry_run:
        console.print(f"Would run: cd {repo_dir} && {' '.join(cmd)}")
        return True

    try:
        before = _mutation_context(repo_dir)
        target = _pull_target(repo_dir, before)
        now = _assert_context(repo_dir, before)
        if _pull_target(repo_dir, now) != target:
            raise ValidationError("Git pull target changed during the operation.")
        cmd.extend(["--", target.remote, target.ref])
        run_cancellable(
            cmd, cwd=repo_dir, check=True, capture_output=not verbose, step="git pull"
        )
        console.print("[green]Pulled changes from remote repository[/green]")
        return True
    except ValidationError as exc:
        console.print(f"[red]Git pull refused: {exc}[/red]")
        return False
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
        _verified_git_dir(repo_dir)
        result = run_cancellable(
            cmd,
            mutating=False,
            cwd=repo_dir,
            check=True,
            capture_output=True,
            text=True,
        )
    except (subprocess.CalledProcessError, ValidationError) as e:
        console.print(f"[red]Error checking git status: {e}[/red]")
        return False

    output = result.stdout.strip()
    if output:
        console.print(output, markup=False, highlight=False)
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
        return sorted(
            {
                host
                for host in get_hosts()
                if host != current_host and not is_chroot_host(host)
            }
        )
    return []


def execute_git_plan(action, target_hosts, *, local, remote):
    """Execute an ordered plan with a single stop/continue policy for both UIs.

    The caller owns presentation; this function owns the durable boundaries.
    Remote commands are resolved before starting any unit.
    """
    if action not in {"git-push", "git-pull"}:
        raise ValidationError("Unsupported Git execution action.")
    batch = prepare_host_batch(target_hosts, "git")
    remote_action = "pull" if action == "git-push" else "push"
    commands = {}
    for route in batch.routes:
        with batch.bind(route.host):
            commands[route.host] = _remote_dotcli_command_for_host(
                route.host, "git", remote_action
            )
    return execute_host_batch(
        batch,
        lambda host: remote(host, commands[host]),
        succeeded=bool,
        local=local,
        local_first=action == "git-push",
    )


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
    return _git_batch_result(outcomes, "Git push")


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
    return _git_batch_result(outcomes, "Git pull")


def _git_batch_result(outcomes, label):
    successes = [item.target for item in outcomes if item.ok]
    failures = [item.target for item in outcomes if not item.ok and not item.reason]
    warnings = [f"{item.target}: {item.reason}" for item in outcomes if item.reason]
    warnings.extend(
        f"{item.target}: Effects uncertain; reconcile before retrying."
        for item in outcomes
        if item.uncertain
    )
    for warning in warnings:
        Console().print(warning, markup=False)
    if failures or warnings:
        return OperationResult.failure(
            f"{label} completed with failures",
            successes=successes,
            failures=failures or [item.target for item in outcomes if item.reason],
            warnings=warnings,
        )
    return OperationResult.success(f"{label} completed", successes=successes)


def git_status_main(args):
    """Run git status with a typed result."""
    if git_status(dry_run=args.dry_run, verbose=args.verbose):
        return OperationResult.success("Git status completed", successes=("local",))
    return OperationResult.failure("Git status failed", failures=("local",))


def _parse_conflicts(porcelain: bytes) -> list[ConflictEntry]:
    """Parse Git porcelain v1 -z without decoding or normalizing path bytes."""
    if not isinstance(porcelain, bytes) or (
        porcelain and not porcelain.endswith(b"\0")
    ):
        raise ValidationError("Invalid NUL-delimited Git status.")
    records = porcelain[:-1].split(b"\0") if porcelain else []
    entries = []
    index = 0
    while index < len(records):
        row = records[index]
        index += 1
        if len(row) < 4 or row[2:3] != b" ":
            raise ValidationError("Invalid Git status record.")
        try:
            status = row[:2].decode("ascii")
        except UnicodeDecodeError as exc:
            raise ValidationError("Invalid Git status code.") from exc
        if status not in UNMERGED_STATUSES and any(c in status for c in "RC"):
            # -z lists the rename/copy destination first, followed by the source.
            if index >= len(records) or not records[index]:
                raise ValidationError("Incomplete Git rename record.")
            index += 1
        if status in UNMERGED_STATUSES:
            entries.append(ConflictEntry(status, os.fsdecode(row[3:])))
    return entries


def _git_state(repo_dir: Path) -> str:
    return _state_in_git_dir(_verified_git_dir(repo_dir))


def _continue_command_for_state(state: str) -> list[str]:
    if state == "rebase":
        return _foreground_git("rebase", "--continue")
    if state == "cherry-pick":
        return _foreground_git("cherry-pick", "--continue")
    if state == "revert":
        return _foreground_git("revert", "--continue")
    if state == "merge":
        return _foreground_git("merge", "--continue")
    raise ValidationError("Unrecognized Git continuation state.")


def _resolution_commands(entry: ConflictEntry) -> list[list[str]]:
    if entry.status in THEIRS_DELETE_STATUSES:
        return [["git", "--literal-pathspecs", "rm", "--", entry.path]]
    if entry.status in THEIRS_CHECKOUT_STATUSES:
        return [
            ["git", "--literal-pathspecs", "checkout", "--theirs", "--", entry.path],
            ["git", "--literal-pathspecs", "add", "--", entry.path],
        ]
    return []


def _index_entries(raw: bytes) -> dict[str, dict[int, tuple[str, str]]]:
    """Native index stage records, including exact mode and object identity."""
    if not isinstance(raw, bytes) or (raw and not raw.endswith(b"\0")):
        raise ValidationError("Invalid Git index observation.")
    result: dict[str, dict[int, tuple[str, str]]] = {}
    for record in raw[:-1].split(b"\0") if raw else []:
        try:
            metadata, filename = record.split(b"\t", 1)
            mode, oid, stage = metadata.decode("ascii").split(" ")
            if (
                mode not in {"100644", "100755", "120000", "160000"}
                or len(oid) not in {40, 64}
                or any(c not in "0123456789abcdef" for c in oid)
                or stage not in {"0", "1", "2", "3"}
                or not filename
            ):
                raise ValueError("invalid index entry")
            path = os.fsdecode(filename)
            slots = result.setdefault(path, {})
            if int(stage) in slots:
                raise ValueError("duplicate stage")
            slots[int(stage)] = (mode, oid)
        except (ValueError, UnicodeError) as exc:
            raise ValidationError("Invalid Git index record.") from exc
    return result


def _review_conflict_index(repo: Path, entries: list[ConflictEntry]):
    stages = _index_entries(_git_read(repo, "ls-files", "--unmerged", "-z") or b"")
    if len(entries) != len(stages) or {entry.path for entry in entries} != set(stages):
        raise ValidationError("Git status and unmerged index disagree.")
    for entry in entries:
        slots = stages[entry.path]
        if (3 in slots) != (entry.status in THEIRS_CHECKOUT_STATUSES) or 0 in slots:
            raise ValidationError("Conflict status and stage 3 disagree.")
        if any(mode == "160000" for mode, _oid in slots.values()):
            raise ValidationError(
                "Submodule conflicts require explicit Git resolution."
            )
    return stages


def _check_conflict_path(repo: Path, path: str, expected):
    raw = (
        _git_read(repo, "--literal-pathspecs", "ls-files", "--stage", "-z", "--", path)
        or b""
    )
    records = _index_entries(raw)
    if set(records) - {path} or records.get(path, {}) != expected:
        raise ValidationError("Git index path differs from the reviewed resolution.")


def resolve_conflicts(dry_run=False, verbose=False):
    """Resolve conflicts using index stage 3 (the replayed commit in a rebase)."""
    console = Console()
    repo_dir = repository_root(require=True)

    if not repo_dir.exists():
        console.print(f"[red]Error: DOTCLI directory {repo_dir} does not exist[/red]")
        return False

    try:
        state = _git_state(repo_dir)
        status_result = run_cancellable(
            [
                "git",
                "--no-optional-locks",
                "status",
                "--porcelain=v1",
                "-z",
                "--untracked-files=no",
            ],
            mutating=False,
            cwd=repo_dir,
            capture_output=True,
            check=True,
        )
        conflicted_files = _parse_conflicts(status_result.stdout)
    except (subprocess.CalledProcessError, ValidationError) as e:
        console.print(f"[red]Error checking git status: {e}[/red]")
        return False

    if not conflicted_files:
        if state != "none":
            console.print(
                "[yellow]No unresolved paths; Git operation still in progress.[/yellow]"
            )
            return False
        console.print("[green]No merge conflicts found[/green]")
        return True

    if state not in {"merge", "rebase", "cherry-pick", "revert"}:
        console.print(
            "[red]Refusing conflict resolution outside a recognized Git operation[/red]"
        )
        return False
    try:
        reviewed = _review_conflict_index(repo_dir, conflicted_files)
    except ValidationError as exc:
        console.print(f"[red]Git conflict resolution refused: {exc}[/red]")
        return False
    if dry_run:
        descriptions = ", ".join(
            f"{entry.status} {entry.path!r}" for entry in conflicted_files
        )
        console.print(
            f"Would resolve conflicts by accepting index stage 3 during {state}: {descriptions}",
            markup=False,
            highlight=False,
        )
        return True

    env = dict(os.environ)
    env.setdefault("GIT_EDITOR", "true")
    env.setdefault("GIT_SEQUENCE_EDITOR", "true")
    for entry in conflicted_files:
        commands = _resolution_commands(entry)
        if not commands:
            console.print(
                f"[red]Unsupported conflict status {entry.status} for {entry.path}[/red]"
            )
            return False
        try:
            if _git_state(repo_dir) != state:
                raise ValidationError(
                    "Git operation changed during conflict resolution."
                )
            _check_conflict_path(repo_dir, entry.path, reviewed[entry.path])
        except ValidationError as exc:
            console.print(f"[red]Git conflict resolution refused: {exc}[/red]")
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
        expected = {0: reviewed[entry.path][3]} if 3 in reviewed[entry.path] else {}
        try:
            _check_conflict_path(repo_dir, entry.path, expected)
        except ValidationError as exc:
            console.print(f"[red]Git conflict resolution refused: {exc}[/red]")
            return False

    try:
        if _git_state(repo_dir) != state or _git_read(
            repo_dir, "ls-files", "--unmerged", "-z"
        ):
            raise ValidationError(
                "Git operation or unresolved index changed; continuation refused."
            )
        for entry in conflicted_files:
            expected = {0: reviewed[entry.path][3]} if 3 in reviewed[entry.path] else {}
            _check_conflict_path(repo_dir, entry.path, expected)
        continue_cmd = _continue_command_for_state(state)
        run_cancellable(
            continue_cmd,
            step="git continuation",
            cwd=repo_dir,
            check=True,
            capture_output=not verbose,
            env=env,
        )
        if _git_state(repo_dir) != "none" or _git_read(
            repo_dir, "ls-files", "--unmerged", "-z"
        ):
            raise ValidationError(
                "Git continuation stopped at another unresolved operation."
            )
        console.print(
            f"[green]Git conflicts resolved and {state} continuation completed[/green]"
        )
        return True
    except (subprocess.CalledProcessError, ValidationError) as e:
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
