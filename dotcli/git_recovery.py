"""Read-only recovery evidence and reviewed native Git continuation (M27)."""

from __future__ import annotations

import hashlib
import os
import re
import stat
from pathlib import Path

from . import git
from .cancellation import checkpoint, mark_uncertain, run_cancellable
from .errors import ValidationError
from .paths import repository_root

_MARKERS = (
    "MERGE_HEAD",
    "MERGE_MSG",
    "MERGE_MODE",
    "MERGE_AUTOSTASH",
    "AUTO_MERGE",
    "CHERRY_PICK_HEAD",
    "REVERT_HEAD",
    "REBASE_HEAD",
    "ORIG_HEAD",
    "SQUASH_MSG",
    "rebase-merge",
    "rebase-apply",
    "sequencer",
    "BISECT_START",
    "index.lock",
)
_SUPPORTED = {"merge", "rebase", "cherry-pick", "revert"}
_LIMIT = 32 * 1024 * 1024


def _add(digest, key: str, data: bytes) -> None:
    name = os.fsencode(key)
    for value in (name, data):
        digest.update(len(value).to_bytes(8, "big"))
        digest.update(value)


def _marker_inventory(directory: Path, digest) -> dict[str, bytes]:
    """Bounded native metadata reads; never traverse symlinks or special files."""
    result: dict[str, bytes] = {}
    budget = _LIMIT
    count = 0

    def visit(path: Path, name: str):
        nonlocal budget, count
        checkpoint()
        count += 1
        if count > 4096:
            raise ValidationError("Git recovery metadata inventory is too large.")
        try:
            before = path.lstat()
        except FileNotFoundError:
            _add(digest, name, b"absent")
            return
        if stat.S_ISDIR(before.st_mode):
            _add(digest, name, b"directory")
            for child in sorted(path.iterdir(), key=lambda p: os.fsencode(p.name)):
                visit(child, name + "/" + child.name)
            after = path.lstat()
            if (before.st_ino, before.st_dev, before.st_mtime_ns) != (
                after.st_ino,
                after.st_dev,
                after.st_mtime_ns,
            ):
                raise ValidationError("Git recovery metadata changed; inspect again.")
            return
        if not stat.S_ISREG(before.st_mode) or before.st_size > budget:
            raise ValidationError("Unsafe or oversized Git recovery metadata.")
        with os.fdopen(
            os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
        ) as stream:
            opened = os.fstat(stream.fileno())
            if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (
                before.st_dev,
                before.st_ino,
            ):
                raise ValidationError("Git recovery metadata changed; inspect again.")
            data = stream.read(budget + 1)
            after = os.fstat(stream.fileno())
        if len(data) > budget or (
            opened.st_size,
            opened.st_mtime_ns,
            opened.st_ctime_ns,
        ) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise ValidationError("Git recovery metadata changed; inspect again.")
        budget -= len(data)
        result[name] = data
        _add(digest, name, b"file\0" + data)

    for name in _MARKERS:
        visit(directory / name, name)
    return result


def _status_counts(raw: bytes) -> dict[str, int]:
    if raw and not raw.endswith(b"\0"):
        raise ValidationError("Invalid Git recovery status.")
    records = iter(raw[:-1].split(b"\0") if raw else [])
    counts = {"staged": 0, "unstaged": 0, "untracked": 0, "ignored": 0, "conflicts": 0}
    for row in records:
        if len(row) < 4 or row[2:3] != b" ":
            raise ValidationError("Invalid Git recovery status record.")
        status = row[:2].decode("ascii")
        if status == "??":
            counts["untracked"] += 1
        elif status == "!!":
            counts["ignored"] += 1
        elif status in git.UNMERGED_STATUSES:
            counts["conflicts"] += 1
        else:
            if any(code in status for code in "RC") and not next(records, b""):
                raise ValidationError("Incomplete Git recovery rename record.")
            if status[0] != " ":
                counts["staged"] += 1
            if status[1] != " ":
                counts["unstaged"] += 1
    return counts


def _observe(repo: Path) -> dict:
    directory = git._verified_git_dir(repo)
    digest = hashlib.sha256(b"dotcli.git-recovery.v1\0")
    _add(digest, "worktree", os.fsencode(repo.resolve()))
    _add(digest, "git-dir", os.fsencode(directory.resolve()))
    state = git._state_in_git_dir(directory)
    _add(digest, "operation", state.encode())
    markers = _marker_inventory(directory, digest)
    head = git._git_line(repo, "rev-parse", "--verify", "HEAD^{commit}")
    branch = (
        git._git_read(repo, "symbolic-ref", "--quiet", "HEAD", allow_missing=True)
        or b""
    )
    index = git._git_read(repo, "ls-files", "--stage", "-z") or b""
    status = (
        git._git_read(
            repo,
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.untrackedCache=false",
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
            "--ignored=matching",
            "--ignore-submodules=none",
        )
        or b""
    )
    flags = git._git_read(repo, "ls-files", "-v", "-z") or b""
    configuration = git._git_read(repo, "config", "--null", "--list") or b""
    for key, value in (
        ("head", head.encode()),
        ("branch", branch),
        ("index", index),
        ("status", status),
        ("configuration", configuration),
        ("index-flags", flags),
    ):
        _add(digest, key, value)
    counts = _status_counts(status)
    stages = git._index_entries(index)
    conflicts = sum(any(stage != 0 for stage in slots) for slots in stages.values())
    reasons = []
    if any(row[:1] == b"S" or row[:1].islower() for row in flags.split(b"\0") if row):
        reasons.append("hidden_index_changes_require_native_review")
    active = sum(
        (
            "MERGE_HEAD" in markers,
            "CHERRY_PICK_HEAD" in markers,
            "REVERT_HEAD" in markers,
        )
    )
    if (
        (active > 1 and state != "rebase")
        or (
            (directory / "rebase-merge").exists()
            and (directory / "rebase-apply").exists()
        )
        or (state in _SUPPORTED and "BISECT_START" in markers)
        or (state == "merge" and (directory / "sequencer").exists())
    ):
        reasons.append("ambiguous_operation")
    if conflicts != counts["conflicts"]:
        reasons.append("index_status_disagreement")
    if conflicts:
        reasons.append("unresolved_conflicts")
    if counts["unstaged"] or counts["untracked"]:
        reasons.append("unreviewed_worktree_changes")
    if state != "none" and state not in _SUPPORTED:
        reasons.append("unsupported_operation")
    if state in {"rebase", "cherry-pick", "revert"} and counts["ignored"]:
        reasons.append("ignored_files_at_risk")
    if any(
        name == "MERGE_AUTOSTASH" or name.endswith("/autostash") for name in markers
    ):
        reasons.append("autostash_requires_native_review")
    if "index.lock" in markers or (directory / "index.lock").exists():
        reasons.append("index_locked")
    todo = markers.get("rebase-merge/git-rebase-todo", b"")
    if any(re.match(rb"\s*(exec|x)\s", line) for line in todo.splitlines()):
        reasons.append("rebase_exec_requires_native_review")
    return {
        "schema": "dotcli.git-recovery.v1",
        "operation": state,
        "head": head,
        "counts": counts,
        "reasons": reasons,
        "status": (
            "idle"
            if state == "none" and not conflicts and not reasons
            else "ready" if state in _SUPPORTED and not reasons else "blocked"
        ),
        "review": digest.hexdigest(),
    }


def inspect_recovery(repo: Path | None = None) -> dict:
    """Read twice so observed drift is never presented as a stable review."""
    if repo is None:
        try:
            repo = repository_root(require=True)
        except RuntimeError as exc:
            raise ValidationError("Managed Git repository is unavailable.") from exc
    first = _observe(repo)
    second = _observe(repo)
    if first != second:
        raise ValidationError("Git recovery state changed; inspect again.")
    return second


def validate_review(review: str, *, approved: bool) -> None:
    if (
        not approved
        or not isinstance(review, str)
        or not re.fullmatch(r"[0-9a-f]{64}", review)
    ):
        raise ValidationError(
            "Explicit approval and an exact Git recovery review are required."
        )


def continue_recovery(review: str, *, approved: bool = False) -> dict:
    """Perform only the reviewed native continuation; never abort, skip or replay."""
    validate_review(review, approved=approved)
    try:
        repo = repository_root(require=True)
    except RuntimeError as exc:
        raise ValidationError("Managed Git repository is unavailable.") from exc
    before = inspect_recovery(repo)
    if before["review"] != review or before["status"] != "ready":
        raise ValidationError(
            "Git recovery review is stale or not ready; inspect again."
        )
    env = dict(
        os.environ,
        GIT_EDITOR="true",
        GIT_SEQUENCE_EDITOR="true",
        GIT_TERMINAL_PROMPT="0",
    )
    # Native Git owns the operation and may stop again. Never automatically retry.
    mark_uncertain()
    result = run_cancellable(
        git._continue_command_for_state(before["operation"]),
        cwd=repo,
        env=env,
        check=False,
        capture_output=True,
        interactive=False,
        step="reviewed Git continuation",
    )
    try:
        after = inspect_recovery(repo)
    except (ValidationError, OSError):
        return {
            "schema": "dotcli.git-recovery-result.v1",
            "status": "stopped",
            "native_exit": result.returncode,
            "previous_review": review,
            "observation": None,
            "reason": "post_operation_observation_unavailable",
        }
    completed = (
        result.returncode == 0
        and after["operation"] == "none"
        and not after["counts"]["conflicts"]
        and not after["counts"]["unstaged"]
        and not after["counts"]["untracked"]
        and not after["counts"]["staged"]
        and not after["reasons"]
    )
    return {
        "schema": "dotcli.git-recovery-result.v1",
        "status": "completed" if completed else "stopped",
        "native_exit": result.returncode,
        "previous_review": review,
        "observation": after,
    }
