"""Real Git repositories: source/route binding and exact conflict semantics."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from dotcli import git
from dotcli.errors import ValidationError
from dotcli.services import git as git_service


def run(repo: Path, *args: str, check=True, env=None):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=check, capture_output=True, env=env
    )


def head(repo):
    return run(repo, "rev-parse", "HEAD").stdout.strip()


def commit(repo, path, content):
    (repo / path).write_bytes(content)
    run(repo, "--literal-pathspecs", "add", "--", path)
    run(repo, "commit", "-m", "change")


def configure(repo):
    run(repo, "config", "user.email", "dotcli@example.invalid")
    run(repo, "config", "user.name", "DotCLI tests")
    run(repo, "config", "commit.gpgsign", "false")
    run(repo, "config", "core.autocrlf", "false")


@pytest.fixture
def pair(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_EDITOR", "true")
    repo = tmp_path / "local"
    remote = tmp_path / "remote.git"
    repo.mkdir()
    run(repo, "init", "-b", "main")
    configure(repo)
    (repo / "dotfiles").mkdir()
    commit(repo, "dotfiles/file", b"base\n")
    run(tmp_path, "init", "--bare", "-b", "main", str(remote))
    run(repo, "remote", "add", "origin", str(remote))
    run(repo, "push", "-u", "origin", "main")
    monkeypatch.setenv("DOTCLI_REPO_ROOT", str(repo))
    return repo, remote


def peer(pair, tmp_path):
    _, remote = pair
    other = tmp_path / "peer"
    run(tmp_path, "clone", str(remote), str(other))
    configure(other)
    return other


def test_exact_push_excludes_unrelated_branch_tags_and_unstaged(pair):
    repo, remote = pair
    original = head(repo)
    run(repo, "branch", "unrelated")
    (repo / "dotfiles/file").write_bytes(b"unstaged\n")
    (repo / "publish").write_bytes(b"staged\n")
    run(repo, "add", "publish")
    run(repo, "tag", "-a", "private", "-m", "not authorized")
    run(repo, "config", "push.followTags", "true")
    assert git_service.git_push() is True
    assert head(remote) == head(repo) != original
    assert run(remote, "for-each-ref", "--format=%(refname)").stdout.splitlines() == [
        b"refs/heads/main"
    ]
    assert run(repo, "status", "--porcelain").stdout == b" M dotfiles/file\n"
    assert run(remote, "show", "HEAD:dotfiles/file").stdout == b"base\n"


@pytest.mark.parametrize(
    "key,value",
    [
        ("remote.origin.push", "+refs/heads/*:refs/heads/*"),
        ("remote.origin.mirror", "true"),
        ("push.default", "matching"),
        ("push.default", "nothing"),
        ("branch.main.merge", "refs/heads/other"),
    ],
)
def test_unsafe_push_routing_refused_before_staging(pair, key, value):
    repo, remote = pair
    old = head(repo)
    (repo / "local-only").write_text("must not stage")
    run(repo, "config", "--replace-all", key, value)
    assert not git.git_push(auto_add=True)
    assert head(repo) == head(remote) == old
    assert run(repo, "status", "--porcelain").stdout == b"?? local-only\n"


def test_multiple_push_urls_refused_before_commit(pair, tmp_path):
    repo, remote = pair
    second = tmp_path / "other.git"
    run(tmp_path, "init", "--bare", str(second))
    for url in (remote, second):
        run(repo, "config", "--add", "remote.origin.pushurl", str(url))
    (repo / "new").write_text("staged")
    run(repo, "add", "new")
    before = head(repo)
    assert not git.git_push()
    assert head(repo) == before
    assert run(repo, "status", "--porcelain").stdout == b"A  new\n"


def test_current_and_upstream_modes_bind_different_destination(pair):
    repo, remote = pair
    run(repo, "switch", "-c", "feature")
    run(repo, "branch", "--set-upstream-to=origin/main")
    commit(repo, "feature", b"first\n")
    run(repo, "config", "push.default", "upstream")
    assert git.git_push()
    assert head(remote) == head(repo)
    assert (
        run(
            remote, "show-ref", "--verify", "refs/heads/feature", check=False
        ).returncode
        != 0
    )
    run(repo, "config", "push.default", "current")
    commit(repo, "feature", b"second\n")
    assert git.git_push()
    assert run(remote, "rev-parse", "refs/heads/feature").stdout.strip() == head(repo)
    assert head(remote) != head(repo)


def test_push_non_fast_forward_preserves_local_and_remote_history(pair, tmp_path):
    repo, remote = pair
    other = peer(pair, tmp_path)
    commit(other, "remote-only", b"remote\n")
    run(other, "push")
    commit(repo, "local-only", b"local\n")
    local, upstream = head(repo), head(remote)
    assert not git.git_push()
    assert head(repo) == local and head(remote) == upstream


def test_pull_fast_forward_ignores_rebase_and_autostash_config(pair, tmp_path):
    repo, remote = pair
    other = peer(pair, tmp_path)
    commit(other, "remote-only", b"remote\n")
    run(other, "push")
    run(repo, "config", "pull.rebase", "true")
    run(repo, "config", "rebase.autoStash", "true")
    (repo / "dotfiles/file").write_bytes(b"local unstaged\n")
    assert git_service.git_pull() is True
    assert head(repo) == head(remote)
    assert (repo / "dotfiles/file").read_bytes() == b"local unstaged\n"
    assert run(repo, "stash", "list").stdout == b""


def test_pull_divergence_does_not_merge_rebase_or_stash(pair, tmp_path):
    repo, remote = pair
    other = peer(pair, tmp_path)
    commit(other, "remote-only", b"remote\n")
    run(other, "push")
    commit(repo, "local-only", b"local\n")
    run(repo, "config", "pull.rebase", "true")
    run(repo, "config", "pull.ff", "false")
    run(repo, "config", "rebase.autoStash", "true")
    (repo / "dotfiles/file").write_bytes(b"local unstaged\n")
    local, upstream = head(repo), head(remote)
    assert not git.git_pull()
    assert head(repo) == local and head(remote) == upstream
    assert git._git_state(repo) == "none"
    assert run(repo, "stash", "list").stdout == b""
    assert (repo / "dotfiles/file").read_bytes() == b"local unstaged\n"


def test_pull_refuses_fetch_mapping_into_local_branch(pair):
    repo, _ = pair
    run(
        repo,
        "config",
        "--add",
        "remote.origin.fetch",
        "+refs/heads/main:refs/heads/other",
    )
    assert not git.git_pull()
    assert (
        run(repo, "show-ref", "--verify", "refs/heads/other", check=False).returncode
        != 0
    )


def test_detached_head_and_routing_env_refused_before_staging(pair, monkeypatch):
    repo, _ = pair
    (repo / "new").write_text("untracked")
    run(repo, "switch", "--detach")
    assert not git.git_push(auto_add=True)
    assert not git.git_pull()
    run(repo, "switch", "main")
    monkeypatch.setenv("GIT_INDEX_FILE", str(repo / "other-index"))
    assert not git.git_push(auto_add=True)
    assert not (repo / "other-index").exists()
    monkeypatch.delenv("GIT_INDEX_FILE")
    assert run(repo, "status", "--porcelain").stdout == b"?? new\n"


def test_nested_directory_not_accepted_as_repo(pair, monkeypatch):
    repo, remote = pair
    nested = repo / "nested"
    (nested / "dotfiles").mkdir(parents=True)
    (nested / "new").write_text("do not stage")
    monkeypatch.setenv("DOTCLI_REPO_ROOT", str(nested))
    old = head(repo)
    assert not git.git_push(auto_add=True)
    assert head(repo) == head(remote) == old
    assert run(repo, "status", "--porcelain").stdout == b"?? nested/\n"


def test_linked_worktree_conflicts_use_literal_paths_and_correct_state(
    pair, tmp_path, monkeypatch
):
    repo, remote = pair
    paths = [
        "dotfiles/[x] -> literal\nfile",
        "dotfiles/:magic?\rname",
        "dotfiles/space name",
    ]
    for path in paths:
        commit(repo, path, b"base\n")
    commit(repo, "dotfiles/unrelated", b"untouched\n")
    run(repo, "branch", "incoming")
    work = tmp_path / "linked"
    run(repo, "worktree", "add", "-b", "linked", str(work))
    run(repo, "switch", "incoming")
    for path in paths:
        commit(repo, path, b"theirs\n")
    run(repo, "switch", "main")
    for path in paths:
        commit(work, path, b"ours\n")
    before = head(work)
    assert run(work, "merge", "incoming", check=False).returncode != 0
    monkeypatch.setenv("DOTCLI_REPO_ROOT", str(work))
    assert (work / ".git").is_file() and git._git_state(work) == "merge"
    status = run(work, "status", "--porcelain=v1", "-z").stdout
    assert git.git_push(auto_add=True) is False
    assert git.git_pull() is False
    assert git.resolve_conflicts(dry_run=True) is True
    assert run(work, "status", "--porcelain=v1", "-z").stdout == status
    assert git_service.resolve_conflicts() is True
    assert head(work) != before
    assert git._git_state(work) == "none"
    assert run(work, "ls-files", "-u").stdout == b""
    assert all((work / path).read_bytes() == b"theirs\n" for path in paths)
    assert (work / "dotfiles/unrelated").read_bytes() == b"untouched\n"
    assert head(remote) != head(work)


def test_rebase_stage_three_is_replayed_commit(pair):
    repo, _ = pair
    run(repo, "branch", "upstream")
    commit(repo, "dotfiles/file", b"replayed\n")
    run(repo, "switch", "upstream")
    commit(repo, "dotfiles/file", b"new base\n")
    run(repo, "switch", "main")
    assert run(repo, "rebase", "upstream", check=False).returncode != 0
    assert git._git_state(repo) == "rebase"
    assert git.resolve_conflicts()
    assert (repo / "dotfiles/file").read_bytes() == b"replayed\n"
    assert git._git_state(repo) == "none"


def test_modify_delete_conflict_accepts_incoming_deletion(pair):
    repo, _ = pair
    run(repo, "branch", "incoming")
    commit(repo, "dotfiles/file", b"local edit\n")
    run(repo, "switch", "incoming")
    run(repo, "rm", "dotfiles/file")
    run(repo, "commit", "-m", "delete")
    run(repo, "switch", "main")
    assert run(repo, "merge", "incoming", check=False).returncode != 0
    assert git.resolve_conflicts()
    assert not (repo / "dotfiles/file").exists()
    assert git._git_state(repo) == "none"


def test_conflict_status_records_preserve_non_utf8_and_skip_rename_source():
    raw = b"R  target\0UU fake\0UU name\xff\r\n -> x\0AU absent\0"
    entries = git._parse_conflicts(raw)
    assert (
        entries[0].status == "UU"
        and os.fsencode(entries[0].path) == b"name\xff\r\n -> x"
    )
    assert entries[1] == git.ConflictEntry("AU", "absent")
    assert git._resolution_commands(entries[1]) == [
        ["git", "--literal-pathspecs", "rm", "--", "absent"]
    ]
    with pytest.raises(ValidationError):
        git._parse_conflicts(b"UU truncated")
    with pytest.raises(ValidationError):
        git._parse_conflicts(b"R  target\0")


def test_remote_route_change_after_staging_stops_before_push(
    pair, tmp_path, monkeypatch
):
    repo, remote = pair
    other = tmp_path / "other.git"
    run(tmp_path, "init", "--bare", str(other))
    (repo / "new").write_bytes(b"approved staging\n")
    real = git.run_cancellable

    def change_after_commit(argv, **kwargs):
        result = real(argv, **kwargs)
        if kwargs.get("step") == "git commit":
            run(repo, "remote", "set-url", "origin", str(other))
        return result

    monkeypatch.setattr(git, "run_cancellable", change_after_commit)
    original = head(remote)
    assert not git.git_push(auto_add=True)
    assert head(remote) == original and head(repo) != original
    assert run(other, "show-ref", check=False).returncode != 0


def test_pull_does_not_prune_private_tags_or_remote_tracking_refs(pair, tmp_path):
    repo, remote = pair
    other = peer(pair, tmp_path)
    run(repo, "tag", "local-private")
    run(repo, "update-ref", "refs/remotes/origin/retained", head(repo).decode())
    run(repo, "config", "fetch.prune", "true")
    run(repo, "config", "fetch.pruneTags", "true")
    run(repo, "config", "pull.squash", "true")
    commit(other, "remote-new", b"new\n")
    run(other, "tag", "remote-tag")
    run(other, "push", "--tags")
    run(other, "push")
    assert git.git_pull()
    assert head(repo) == head(remote)
    assert run(repo, "show-ref", "--verify", "refs/tags/local-private").returncode == 0
    assert (
        run(repo, "show-ref", "--verify", "refs/remotes/origin/retained").returncode
        == 0
    )
    assert (
        run(
            repo, "show-ref", "--verify", "refs/tags/remote-tag", check=False
        ).returncode
        != 0
    )


def test_triangular_push_uses_named_push_remote_not_upstream(pair, tmp_path):
    repo, remote = pair
    other = tmp_path / "publish.git"
    run(tmp_path, "init", "--bare", "-b", "main", str(other))
    run(repo, "remote", "add", "publish", str(other))
    run(repo, "config", "branch.main.pushRemote", "publish")
    original = head(remote)
    commit(repo, "local", b"change\n")
    assert git.git_push()
    assert head(remote) == original and head(other) == head(repo)
    run(repo, "config", "push.default", "upstream")
    commit(repo, "local", b"second change\n")
    assert not git.git_push()
    assert head(other) != head(repo)


def test_stage_three_mismatch_does_not_commit_wrong_resolution(pair, monkeypatch):
    repo, _ = pair
    run(repo, "branch", "incoming")
    commit(repo, "dotfiles/file", b"ours\n")
    run(repo, "switch", "incoming")
    commit(repo, "dotfiles/file", b"theirs\n")
    run(repo, "switch", "main")
    assert run(repo, "merge", "incoming", check=False).returncode != 0
    original = head(repo)
    real = git.run_cancellable

    def change_checkout(argv, **kwargs):
        result = real(argv, **kwargs)
        if "checkout" in argv and "--theirs" in argv:
            (repo / "dotfiles/file").write_bytes(b"wrong result\n")
        return result

    monkeypatch.setattr(git, "run_cancellable", change_checkout)
    assert not git.resolve_conflicts()
    assert head(repo) == original and git._git_state(repo) == "merge"
    assert run(repo, "show", ":dotfiles/file").stdout == b"wrong result\n"
    assert (
        not git.resolve_conflicts()
    )  # no implicit continuation of reviewed/failed work


def test_submodule_conflict_refused_before_any_resolution(pair):
    repo, _ = pair
    original = head(repo)
    oid = original.decode()
    # Real unmerged Git index with a gitlink conflict. The worktree must not
    # be staged as if an arbitrary checked-out submodule HEAD were stage 3.
    raw = f"160000 {oid} 2\tmodule\n160000 {oid} 3\tmodule\n".encode()
    subprocess.run(
        ["git", "-C", str(repo), "update-index", "--index-info"], input=raw, check=True
    )
    (repo / ".git/MERGE_HEAD").write_text(oid + "\n")
    index = (repo / ".git/index").read_bytes()
    assert not git.resolve_conflicts(dry_run=True)
    assert not git.resolve_conflicts()
    assert head(repo) == original and (repo / ".git/index").read_bytes() == index


def test_status_rejects_wrong_git_environment(pair, monkeypatch):
    repo, _ = pair
    monkeypatch.setenv("GIT_CONFIG", str(repo / "other-config"))
    assert not git.git_status()
    assert not git.git_push(auto_add=True)
    assert not git.git_pull()
    assert not git.resolve_conflicts()
    assert not (repo / "other-config").exists()
