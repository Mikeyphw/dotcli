"""M29 tests exercise the actual sender/receiver rsync protocol where installed."""

import os
import shutil
import stat
from pathlib import Path

import pytest

from dotcli import rsync
from dotcli.errors import ValidationError
from dotcli.rsync_policy import remote_home, transfer_options, validate_source


@pytest.mark.parametrize(
    "value",
    [
        "",
        "/",
        "relative",
        "~/home",
        "/a/../b",
        "/a/./b",
        "/a//b",
        "/a/*",
        "/a/[x]",
        "/a\n",
        False,
    ],
)
def test_invalid_remote_homes(value):
    with pytest.raises(ValidationError):
        remote_home(value)


def test_source_boundary(tmp_path):
    source = tmp_path / "dotfiles"
    source.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(source, target_is_directory=True)
    assert validate_source(source, home) == source
    for candidate in (Path("."), tmp_path, home, alias, source / "missing"):
        with pytest.raises(ValidationError):
            validate_source(candidate, home)
    with pytest.raises(ValidationError):
        validate_source(source, home, state=source / "private-state")


@pytest.mark.parametrize("dry", [True, False])
def test_invalid_destination_is_refused_before_wake(monkeypatch, tmp_path, dry):
    monkeypatch.setattr(
        rsync,
        "get_host_metadata",
        lambda host: {"ssh_host": "phone", "home": "/home/../other"},
    )
    monkeypatch.setattr(rsync, "DOTFILES_DIR", tmp_path)
    monkeypatch.setattr(
        rsync, "_dispatch_transport", lambda *a, **k: pytest.fail("unexpected dispatch")
    )
    with pytest.raises(ValidationError, match="Unsafe rsync home"):
        rsync.rsync_sync_result("phone", dry_run=dry)


def test_fixed_policy_never_deletes_or_uses_inplace():
    destination, options = transfer_options("/home/user")
    assert destination == "/home/user/.dotfiles"
    assert {
        "--protect-args",
        "--safe-links",
        "--no-owner",
        "--no-group",
        "--no-specials",
        "--no-devices",
        "--one-file-system",
        "--itemize-changes",
    } <= set(options)
    for prefix in (
        "--delete",
        "--remove-source-files",
        "--inplace",
        "--partial",
        "--copy-links",
        "--keep-dirlinks",
    ):
        assert not any(opt.startswith(prefix) for opt in options)


@pytest.fixture
def native_transfer(tmp_path, monkeypatch):
    if not shutil.which("rsync"):
        pytest.skip("Native rsync executable unavailable")
    home = tmp_path / "receiver's home"
    home.mkdir()
    source = tmp_path / "source"
    source.mkdir()
    local_home = tmp_path / "local-home"
    local_home.mkdir()
    helpers = tmp_path / "helpers"
    helpers.mkdir()
    # Execute the *actual* rsync receiver in an isolated directory instead of
    # pretending a mocked SSH/rsync exit proves transfer behavior. SSH host-key
    # checks themselves still require independent OpenSSH integration.
    rsh = helpers / "ssh"
    rsh.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "args=sys.argv[1:]\n"
        "while args and args[0] in ('-o','-p','-l'): args=args[2:]\n"
        "assert args and args[0]=='receiver'\n"
        "env=dict(os.environ, HOME=os.environ['M29_REMOTE_HOME'])\n"
        "os.execvpe('sh',['sh','-c',' '.join(args[1:])],env)\n"
    )
    rsh.chmod(0o755)
    monkeypatch.setenv("PATH", str(helpers) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("M29_REMOTE_HOME", str(home))
    monkeypatch.setenv("HOME", str(local_home))
    monkeypatch.setattr(rsync, "DOTFILES_DIR", source)
    metadata = {"ssh_host": "receiver", "home": str(home)}
    monkeypatch.setattr(rsync, "get_host_metadata", lambda host: dict(metadata))
    return source, home, metadata


@pytest.mark.parametrize("explicit", [True, False])
def test_actual_rsync_preview_and_non_deleting_copy(native_transfer, explicit):
    source, home, metadata = native_transfer
    if not explicit:
        metadata.pop("home")
    target = home / ".dotfiles"
    target.mkdir()
    (target / "unmanaged").write_text("preserve")
    (source / "new file").write_text("new payload")
    (source / "updated").write_text("changed content")
    (target / "updated").write_text("old")
    (source / "internal").symlink_to("new file")
    outside = source.parent / "outside"
    outside.write_text("outside")
    (source / "external").symlink_to(outside)
    (source / "fifo").parent.mkdir(exist_ok=True)
    os.mkfifo(source / "fifo")
    (source / "privileged").write_text("ordinary payload")
    (source / "privileged").chmod(0o6755)
    for name in [
        ".git/config",
        "nested/.ssh/key",
        ".gnupg/key",
        "bin/env.secrets.yaml",
        ".config/dotcli/generated/private",
        ".local/state/dotcli/history",
    ]:
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("never transfer")
    (source / "bin/env.secrets.yaml.openssl").write_bytes(b"Salted__fixture ciphertext")
    preview = rsync.rsync_sync_result("receiver", dry_run=True)
    assert preview.ok, preview.diagnostics
    assert "new file" in preview.stdout and "updated" in preview.stdout
    assert {p.name for p in target.iterdir()} == {"unmanaged", "updated"}
    assert (target / "updated").read_text() == "old"
    result = rsync.rsync_sync_result("receiver")
    assert result.ok, result.diagnostics
    assert (target / "new file").read_text() == "new payload"
    assert (target / "updated").read_text() == "changed content"
    assert (target / "unmanaged").read_text() == "preserve"
    assert (target / "internal").readlink() == Path("new file")
    assert not (target / "external").is_symlink()
    assert not (target / "fifo").exists()
    assert stat.S_IMODE((target / "privileged").stat().st_mode) == 0o755
    for name in [
        ".git/config",
        "nested/.ssh/key",
        ".gnupg/key",
        "bin/env.secrets.yaml",
        ".config/dotcli/generated/private",
        ".local/state/dotcli/history",
    ]:
        assert not (target / name).exists()
    assert (
        target / "bin/env.secrets.yaml.openssl"
    ).read_bytes() == b"Salted__fixture ciphertext"
    assert outside.read_text() == "outside"
    assert rsync.rsync_sync_result("receiver").ok


@pytest.mark.parametrize("explicit", [True, False])
@pytest.mark.parametrize(
    "kind", ["root-symlink", "root-file", "home-symlink", "hardlink"]
)
def test_receiver_refuses_unsafe_destination(
    native_transfer, monkeypatch, explicit, kind
):
    source, home, metadata = native_transfer
    (source / "payload").write_text("new")
    protected = home.parent / "protected"
    protected.mkdir()
    sentinel = protected / "payload"
    sentinel.write_text("unchanged")
    sentinel.chmod(0o600)
    target = home / ".dotfiles"
    if kind == "root-symlink":
        target.symlink_to(protected, target_is_directory=True)
    elif kind == "root-file":
        target.write_text("existing file")
    elif kind == "home-symlink":
        home.rmdir()
        home.symlink_to(protected, target_is_directory=True)
    elif kind == "hardlink":
        target.mkdir()
        os.link(sentinel, target / "payload")
    if not explicit:
        metadata.pop("home")
    for dry in (True, False):
        result = rsync.rsync_sync_result("receiver", dry_run=dry)
        assert not result.ok, result.diagnostics
        assert "unsafe rsync destination" in result.stderr
        assert result.remote_effects_uncertain is (not dry)
        assert result.attempts == 1
        assert sentinel.read_text() == "unchanged"
        assert stat.S_IMODE(sentinel.stat().st_mode) == 0o600
    if kind == "root-file":
        assert target.read_text() == "existing file"


def test_native_receiver_does_not_follow_nested_destination_symlink(native_transfer):
    source, home, _ = native_transfer
    (source / "sub").mkdir()
    (source / "sub/payload").write_text("new")
    protected = home.parent / "protected"
    protected.mkdir()
    (protected / "payload").write_text("unchanged")
    target = home / ".dotfiles"
    target.mkdir()
    (target / "sub").symlink_to(protected, target_is_directory=True)
    result = rsync.rsync_sync_result("receiver")
    assert result.ok, result.diagnostics
    assert not (target / "sub").is_symlink()
    assert (target / "sub/payload").read_text() == "new"
    assert (protected / "payload").read_text() == "unchanged"


def test_remote_guard_refuses_bad_default_home(native_transfer, monkeypatch):
    _, _, metadata = native_transfer
    metadata.pop("home")
    monkeypatch.setenv("M29_REMOTE_HOME", "/")
    result = rsync.rsync_sync_result("receiver", dry_run=True)
    assert not result.ok
    assert "unsafe rsync destination" in result.stderr


def test_unrecognized_secret_store_refused_before_dispatch(
    native_transfer, monkeypatch
):
    source, _, _ = native_transfer
    (source / "bin").mkdir()
    (source / "bin/env.secrets.yaml.openssl").write_text("private plaintext")
    monkeypatch.setattr(
        rsync, "_dispatch_transport", lambda *a, **k: pytest.fail("unexpected dispatch")
    )
    with pytest.raises(
        ValidationError, match="Unsafe rsync secret-store input"
    ) as caught:
        rsync.rsync_sync_result("receiver")
    assert "private plaintext" not in str(caught.value)


def test_source_config_symlink_refused_before_transfer(tmp_path):
    home = tmp_path / "home"
    source = tmp_path / "source"
    home.mkdir()
    source.mkdir()
    (source / "bin").symlink_to(home, target_is_directory=True)
    with pytest.raises(ValidationError, match="Unsafe rsync configuration directory"):
        validate_source(source, home)


def test_dry_run_missing_destination_then_service_live_sync(native_transfer):
    from dotcli.services import rsync as service

    source, home, _ = native_transfer
    (source / "payload").write_text("created")
    assert service.rsync_sync_result("receiver", dry_run=True).ok
    assert not (home / ".dotfiles").exists()
    assert service.rsync_sync("receiver")
    assert (home / ".dotfiles/payload").read_text() == "created"


def test_nonempty_destination_directory_is_not_recursively_deleted(native_transfer):
    source, home, _ = native_transfer
    (source / "collision").write_text("new file")
    existing = home / ".dotfiles/collision"
    existing.mkdir(parents=True)
    (existing / "unmanaged").write_text("preserve")
    result = rsync.rsync_sync_result("receiver")
    assert not result.ok and result.remote_effects_uncertain
    assert (existing / "unmanaged").read_text() == "preserve"


def test_receiver_refuses_when_native_find_fails(native_transfer, monkeypatch):
    source, home, _ = native_transfer
    (source / "payload").write_text("new")
    target = home / ".dotfiles"
    target.mkdir()
    bad_find = home.parent / "helpers/find"
    bad_find.write_text("#!/bin/sh\nexit 2\n")
    bad_find.chmod(0o755)
    result = rsync.rsync_sync_result("receiver")
    assert not result.ok and result.remote_effects_uncertain
    assert not (target / "payload").exists()
    assert "unsafe rsync destination" in result.stderr
