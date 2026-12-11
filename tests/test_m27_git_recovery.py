"""Actual native Git operation recovery with non-mutating review and explicit approval."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from dotcli import git_recovery as recovery
from dotcli.errors import ValidationError
from tests.test_m26_git_correctness import commit, configure, head, run


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_EDITOR", "true")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    repo = tmp_path / "repo"
    repo.mkdir()
    run(repo, "init", "-b", "main")
    configure(repo)
    (repo / "dotfiles").mkdir()
    commit(repo, "dotfiles/.keep", b"managed\n")
    commit(repo, "file", b"base\n")
    monkeypatch.setenv("DOTCLI_REPO_ROOT", str(repo))
    return repo


def interrupted(repo, operation="merge", *, resolve=False):
    run(repo, "checkout", "-b", "other")
    commit(repo, "file", b"other\n")
    run(repo, "checkout", "main")
    commit(repo, "file", b"main\n")
    if operation == "rebase":
        result = run(repo, "rebase", "other", check=False)
    else:
        result = run(repo, operation, "other", check=False)
    assert result.returncode != 0
    if resolve:
        (repo / "file").write_bytes(b"resolved\n")
        run(repo, "add", "file")


def test_idle_inspection_no_writes(repo):
    index = repo / ".git/index"
    before = (index.read_bytes(), index.stat().st_mtime_ns)
    result = recovery.inspect_recovery()
    assert result["status"] == "idle" and result == recovery.inspect_recovery()
    assert before == (index.read_bytes(), index.stat().st_mtime_ns)
    assert not (repo.parent / "state").exists()


@pytest.mark.parametrize("operation", ["merge", "cherry-pick", "rebase"])
def test_continue_native_operations(repo, operation):
    interrupted(repo, operation, resolve=True)
    result = recovery.inspect_recovery()
    assert result["operation"] == operation and result["status"] == "ready", result
    old = head(repo)
    finished = recovery.continue_recovery(result["review"], approved=True)
    assert finished["status"] == "completed", finished
    assert head(repo) != old and (repo / "file").read_bytes() == b"resolved\n"
    assert recovery.inspect_recovery()["status"] == "idle"
    with pytest.raises(ValidationError):
        recovery.continue_recovery(result["review"], approved=True)


def test_continue_revert(repo):
    commit(repo, "file", b"first\n")
    target = head(repo).decode()
    commit(repo, "file", b"second\n")
    assert run(repo, "revert", "--no-edit", target, check=False).returncode != 0
    (repo / "file").write_bytes(b"reverted\n")
    run(repo, "add", "file")
    review = recovery.inspect_recovery()
    assert review["operation"] == "revert" and review["status"] == "ready"
    assert (
        recovery.continue_recovery(review["review"], approved=True)["status"]
        == "completed"
    )
    assert (repo / "file").read_bytes() == b"reverted\n"


def test_unmerged_refused_without_changes(repo):
    interrupted(repo)
    before = (repo / "file").read_bytes()
    index = run(repo, "ls-files", "--stage", "-z").stdout
    result = recovery.inspect_recovery()
    assert result["status"] == "blocked" and result["counts"]["conflicts"] == 1
    with pytest.raises(ValidationError):
        recovery.continue_recovery(result["review"], approved=True)
    assert before == (repo / "file").read_bytes()
    assert index == run(repo, "ls-files", "--stage", "-z").stdout


@pytest.mark.parametrize(
    "kind", ["staged", "unstaged", "untracked", "metadata", "config"]
)
def test_stale_review_refuses_changes(repo, kind):
    interrupted(repo, resolve=True)
    before = recovery.inspect_recovery()
    assert before["status"] == "ready"
    if kind in {"staged", "unstaged"}:
        (repo / "file").write_bytes(b"changed\n")
        if kind == "staged":
            run(repo, "add", "file")
    elif kind == "untracked":
        (repo / "untracked").write_bytes(b"private\n")
    elif kind == "metadata":
        (repo / ".git/MERGE_MSG").write_text("Changed merge message\n")
    else:
        run(repo, "config", "user.name", "Changed")
    old = head(repo)
    with pytest.raises(ValidationError):
        recovery.continue_recovery(before["review"], approved=True)
    assert old == head(repo) and (repo / ".git/MERGE_HEAD").exists()


def test_approval_and_autostash_refused(repo):
    interrupted(repo, resolve=True)
    before = recovery.inspect_recovery()
    with pytest.raises(ValidationError):
        recovery.continue_recovery(before["review"])
    (repo / ".git/MERGE_AUTOSTASH").write_bytes(head(repo) + b"\n")
    result = recovery.inspect_recovery()
    assert "autostash_requires_native_review" in result["reasons"]
    with pytest.raises(ValidationError):
        recovery.continue_recovery(result["review"], approved=True)


def test_linked_worktree_review_is_bound(repo, monkeypatch):
    other = repo.parent / "linked"
    run(repo, "worktree", "add", "-b", "linked", str(other))
    before = recovery.inspect_recovery()
    monkeypatch.setenv("DOTCLI_REPO_ROOT", str(other))
    assert before["review"] != recovery.inspect_recovery()["review"]
    monkeypatch.setenv("GIT_INDEX_FILE", str(repo / ".git/index"))
    with pytest.raises(ValidationError):
        recovery.inspect_recovery()


def test_symlink_metadata_refused(repo):
    interrupted(repo, resolve=True)
    message = repo / ".git/MERGE_MSG"
    message.unlink()
    message.symlink_to(repo / "file")
    with pytest.raises(ValidationError, match="Unsafe"):
        recovery.inspect_recovery()


def test_no_false_success_on_native_failure(repo):
    interrupted(repo, resolve=True)
    hook = repo / ".git/hooks/pre-merge-commit"
    # Native merge --continue invokes commit; the pre-commit hook refuses.
    hook = hook.with_name("pre-commit")
    hook.write_text("#!/bin/sh\nexit 9\n")
    hook.chmod(0o755)
    review = recovery.inspect_recovery()
    result = recovery.continue_recovery(review["review"], approved=True)
    assert result["status"] == "stopped" and result["native_exit"] != 0
    assert (repo / ".git/MERGE_HEAD").exists()
    assert (repo / "file").read_bytes() == b"resolved\n"


def test_cli_web_inspection_and_continuation(repo, monkeypatch):
    from dotcli.web.app import CSRF_COOKIE_NAME, create_app
    from tests.test_m13_web_authentication import TOKEN, login

    interrupted(repo, resolve=True)
    cmd = [sys.executable, "-m", "dotcli", "git", "recovery"]
    report = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30)
    expected = json.loads(report.stdout)
    assert not (repo.parent / "state").exists()
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", TOKEN)
    monkeypatch.delenv("DOTCLI_WEB_ALLOW_REMOTE", raising=False)
    with TestClient(
        create_app(), base_url="https://localhost", client=("127.0.0.1", 50000)
    ) as client:
        assert client.get("/api/git/recovery").status_code == 401
        assert login(client).status_code == 303
        page = client.get("/operations")
        assert page.status_code == 200 and 'action="/api/git/continue"' in page.text
        response = client.get("/api/git/recovery")
        assert response.status_code == 200, response.text
        assert response.json() == expected
        assert response.headers["cache-control"] == "no-store"
        form = {
            "csrf_token": client.cookies.get(CSRF_COOKIE_NAME),
            "review": expected["review"],
        }
        assert client.post("/api/git/continue", data=form).status_code == 422
        response = client.post(
            "/api/git/continue", data={**form, "confirm_continue": "yes"}
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "completed"
        assert (
            client.post(
                "/api/git/continue", data={**form, "confirm_continue": "yes"}
            ).status_code
            == 409
        )


def test_rebase_stops_at_next_conflict_without_replay(repo):
    run(repo, "checkout", "-b", "other")
    commit(repo, "file", b"other\n")
    run(repo, "checkout", "main")
    commit(repo, "file", b"first\n")
    commit(repo, "file", b"second\n")
    assert run(repo, "rebase", "other", check=False).returncode != 0
    (repo / "file").write_bytes(b"first resolved differently\n")
    run(repo, "add", "file")
    review = recovery.inspect_recovery()
    result = recovery.continue_recovery(review["review"], approved=True)
    assert result["status"] == "stopped"
    assert result["observation"]["operation"] == "rebase"
    assert result["observation"]["counts"]["conflicts"] == 1
    with pytest.raises(ValidationError):
        recovery.continue_recovery(review["review"], approved=True)
    (repo / "file").write_bytes(b"second resolved\n")
    run(repo, "add", "file")
    next_review = recovery.inspect_recovery()
    assert (
        recovery.continue_recovery(next_review["review"], approved=True)["status"]
        == "completed"
    )


def test_hidden_index_changes_refused(repo):
    interrupted(repo, resolve=True)
    run(repo, "update-index", "--assume-unchanged", "dotfiles/.keep")
    (repo / "dotfiles/.keep").write_text("owner change")
    observed = recovery.inspect_recovery()
    assert "hidden_index_changes_require_native_review" in observed["reasons"]
    with pytest.raises(ValidationError):
        recovery.continue_recovery(observed["review"], approved=True)
    assert (repo / "dotfiles/.keep").read_text() == "owner change"


def test_rebase_ignored_files_and_exec_refused(repo):
    interrupted(repo, "rebase", resolve=True)
    (repo / ".git/info/exclude").write_text("private-file\n")
    (repo / "private-file").write_text("owner ignored content")
    todo = repo / ".git/rebase-merge/git-rebase-todo"
    todo.write_text("exec touch unexpected\n")
    observed = recovery.inspect_recovery()
    assert {"ignored_files_at_risk", "rebase_exec_requires_native_review"} <= set(
        observed["reasons"]
    )
    with pytest.raises(ValidationError):
        recovery.continue_recovery(observed["review"], approved=True)
    assert not (repo / "unexpected").exists()
    assert (repo / "private-file").read_text() == "owner ignored content"


def test_cancel_native_continuation_preserves_operation(repo):
    import threading
    import time

    from dotcli.cancellation import (
        CancellationToken,
        OperationCancelled,
        cancellation_scope,
    )

    interrupted(repo, resolve=True)
    ready = repo.parent / "hook-ready"
    hook = repo / ".git/hooks/pre-commit"
    hook.write_text(f"#!/bin/sh\nprintf ready > '{ready}'\nwhile :; do sleep 1; done\n")
    hook.chmod(0o755)
    review = recovery.inspect_recovery()
    token = CancellationToken()
    errors = []

    def apply():
        with cancellation_scope(token):
            try:
                recovery.continue_recovery(review["review"], approved=True)
            except OperationCancelled as error:
                errors.append(error)

    worker = threading.Thread(target=apply)
    worker.start()
    try:
        deadline = time.monotonic() + 10
        while not ready.exists() and worker.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ready.exists()
    finally:
        token.request()
        worker.join(10)
    assert not worker.is_alive() and len(errors) == 1 and errors[0].recovery_required
    assert (repo / ".git/MERGE_HEAD").exists()
    assert (repo / "file").read_bytes() == b"resolved\n"


def test_cli_continuation_uses_explicit_approval(repo):
    interrupted(repo, resolve=True)
    review = recovery.inspect_recovery()
    cmd = [
        sys.executable,
        "-m",
        "dotcli",
        "git",
        "continue",
        "--review",
        review["review"],
    ]
    unapproved = subprocess.run(
        cmd, check=False, capture_output=True, text=True, timeout=30
    )
    assert unapproved.returncode != 0 and (repo / ".git/MERGE_HEAD").exists()
    approved = subprocess.run(
        [*cmd, "--yes"], check=False, capture_output=True, text=True, timeout=30
    )
    assert approved.returncode == 0, approved.stderr
    assert json.loads(approved.stdout)["status"] == "completed"


def test_zsh_recovery_completion():
    from dotcli.zsh import completion_script

    assert (
        "git) compadd -Q -- push pull status resolve recovery continue"
        in completion_script()
    )


def test_ambiguous_operation_refused(repo):
    interrupted(repo, resolve=True)
    (repo / ".git/BISECT_START").write_text("main\n")
    result = recovery.inspect_recovery()
    assert result["status"] == "blocked" and "ambiguous_operation" in result["reasons"]
    with pytest.raises(ValidationError):
        recovery.continue_recovery(result["review"], approved=True)


def test_failed_post_observation_is_not_success(repo, monkeypatch):
    interrupted(repo, resolve=True)
    original = recovery.inspect_recovery
    report = original()
    calls = 0

    def inspect(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls > 1:
            raise ValidationError("Cannot inspect final state")
        return original(*args, **kwargs)

    monkeypatch.setattr(recovery, "inspect_recovery", inspect)
    result = recovery.continue_recovery(report["review"], approved=True)
    assert result["native_exit"] == 0 and result["status"] == "stopped"
    assert (
        result["observation"] is None
        and result["reason"] == "post_operation_observation_unavailable"
    )
    assert original()["status"] == "idle"
