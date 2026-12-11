"""M02: exercise actual filesystem behavior, not source-pattern assertions."""

from __future__ import annotations

import ctypes
import errno
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from dotcli import config_io, zsh
from dotcli import filesystem_integrity as integrity
from dotcli.asset_transactions import FilesystemTransaction
from dotcli.services.symlinks import SymlinkSpec, apply_symlink_plan


def test_rollback_restores_bytes_mode_owner_timestamps(tmp_path):
    target = tmp_path / "file"
    target.write_bytes(b"original")
    target.chmod(0o640)
    os.utime(target, ns=(1_600_000_000_123_456_789, 1_600_000_002_987_654_321))
    before = target.stat()
    with pytest.raises(RuntimeError, match="late"), FilesystemTransaction([target]):
        config_io.atomic_write_text(target, "candidate", mode=0o700)
        raise RuntimeError("late")
    after = target.stat()
    assert (
        after.st_mode,
        after.st_uid,
        after.st_gid,
        after.st_atime_ns,
        after.st_mtime_ns,
    ) == (
        before.st_mode,
        before.st_uid,
        before.st_gid,
        before.st_atime_ns,
        before.st_mtime_ns,
    )
    assert target.read_bytes() == b"original"
    assert not list(tmp_path.glob(".*.tmp"))


def test_extended_attributes_preserved_in_publish_and_rollback(tmp_path):
    target = tmp_path / "file"
    target.write_text("before")
    if not hasattr(os, "setxattr"):
        pytest.skip("platform has no extended attribute API")
    try:
        os.setxattr(target, "user.dotcli", b"metadata")
    except OSError as exc:
        if exc.errno in (errno.ENOTSUP, errno.EOPNOTSUPP):
            pytest.skip("filesystem does not support user xattrs")
        raise
    config_io.atomic_write_text(target, "updated")
    assert os.getxattr(target, "user.dotcli") == b"metadata"
    with pytest.raises(RuntimeError), FilesystemTransaction([target]):
        os.setxattr(target, "user.dotcli", b"modified")
        os.setxattr(target, "user.extra", b"unwanted")
        raise RuntimeError("rollback")
    assert os.getxattr(target, "user.dotcli") == b"metadata"
    assert "user.extra" not in os.listxattr(target)
    assert target.read_text() == "updated"


def test_symlink_rollback_keeps_target_unmodified_and_restores_link_time(tmp_path):
    original = tmp_path / "original"
    original.write_text("do not touch")
    target = tmp_path / "link"
    target.symlink_to("original")
    os.utime(
        target,
        ns=(1_600_000_000_000_000_000, 1_600_000_001_000_000_000),
        follow_symlinks=False,
    )
    before = target.lstat()
    with pytest.raises(RuntimeError), FilesystemTransaction([target]):
        target.unlink()
        target.symlink_to("missing")
        raise RuntimeError("rollback")
    after = target.lstat()
    assert after.st_mtime_ns == before.st_mtime_ns
    assert os.readlink(target) == "original"
    assert original.read_text() == "do not touch"


@pytest.mark.parametrize("dangling", [False, True])
def test_atomic_config_write_refuses_symlink_leaf(tmp_path, dangling):
    outside = tmp_path / "outside"
    if not dangling:
        outside.write_text("unrelated")
    target = tmp_path / "config"
    target.symlink_to(outside)
    with pytest.raises(ValueError, match="non-regular"):
        config_io.atomic_write_text(target, "candidate")
    assert target.is_symlink()
    if dangling:
        assert not outside.exists()
    else:
        assert outside.read_text() == "unrelated"


def test_parent_replacement_cannot_redirect_rollback(tmp_path):
    parent = tmp_path / "parent"
    parent.mkdir()
    target = parent / "file"
    target.write_text("before")
    moved = tmp_path / "moved"
    with (
        pytest.raises(OSError, match="rollback incomplete.*parent identity changed"),
        FilesystemTransaction([target]),
    ):
        config_io.atomic_write_text(target, "candidate")
        parent.rename(moved)
        parent.mkdir()
        target.write_text("independent")
        raise RuntimeError("late")
    assert target.read_text() == "independent"
    assert (moved / "file").read_text() == "candidate"


def test_new_parent_symlink_is_not_followed_or_removed(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "file").write_text("independent")
    missing = tmp_path / "missing"
    with (
        pytest.raises(OSError, match="rollback incomplete"),
        FilesystemTransaction([missing / "file"]),
    ):
        missing.symlink_to(outside)
        config_io.atomic_write_text(missing / "file", "candidate")
    assert missing.is_symlink()
    assert (outside / "file").read_text() == "independent"


def test_physical_alias_overlap_refused_before_mutation(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)
    (real / "leaf").write_text("before")
    with (
        pytest.raises(ValueError, match="Overlapping physical"),
        FilesystemTransaction([real / "leaf", alias / "leaf"]),
    ):
        pytest.fail("ambiguous physical mutation admitted")
    assert (real / "leaf").read_text() == "before"


@pytest.mark.parametrize("tamper", ["content", "inode"])
def test_changed_backup_preserved_and_rollback_refused(tmp_path, tamper):
    target = tmp_path / "file"
    target.write_text("original")
    backup = tmp_path / "backup"
    with (
        pytest.raises(OSError, match="rollback incomplete.*Original backup changed"),
        FilesystemTransaction([target]) as transaction,
    ):
        transaction.move_aside(target, backup)
        target.write_text("candidate")
        if tamper == "content":
            backup.write_text("modified")
        else:
            snapshot = backup.stat()
            backup.rename(tmp_path / "original-inode")
            backup.write_text("original")
            os.utime(backup, ns=(snapshot.st_atime_ns, snapshot.st_mtime_ns))
        raise RuntimeError("late")
    assert backup.exists()
    assert target.read_text() == "candidate"


def _android_runtime() -> bool:
    return sys.platform == "android" or "/com.termux/" in sys.executable


def _create_hardlink_fixture(target: Path, alias: Path) -> None:
    """Require a real alias when the runtime and filesystem allow one.

    Android may deny link creation even with libc support. Only the real
    integration fixture is conditional; the portable refusal tests below
    must still execute. Never escalate permissions or bypass that policy.
    """
    try:
        python_link = getattr(os, "link", None)
        if python_link is not None:
            try:
                python_link(target, alias)
                return
            except NotImplementedError:
                pass
        # CPython on Android can omit this wrapper although libc and the
        # filesystem support hard links. This is test setup, not a production
        # fallback for atomic publication.
        link = getattr(ctypes.CDLL(None, use_errno=True), "link", None)
        if link is None:
            pytest.skip("neither Python nor libc exposes hard-link creation")
        link.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        link.restype = ctypes.c_int
        if link(os.fsencode(target), os.fsencode(alias)) != 0:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), str(alias))
    except OSError as exc:
        if exc.errno in (errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS):
            pytest.skip(f"hard-link creation unavailable: errno {exc.errno}")
        if _android_runtime() and exc.errno in (errno.EACCES, errno.EPERM):
            pytest.skip(f"Android denied hard-link fixture: errno {exc.errno}")
        raise


@pytest.mark.parametrize("missing_python_link", [False, True])
def test_hardlink_nonmove_refuses_without_splitting_alias(
    tmp_path, monkeypatch, missing_python_link
):
    target = tmp_path / "file"
    target.write_text("original")
    alias = tmp_path / "alias"
    if missing_python_link:
        monkeypatch.delattr(os, "link", raising=False)
    _create_hardlink_fixture(target, alias)
    assert target.stat().st_nlink >= 2
    assert target.stat().st_ino == alias.stat().st_ino
    with (
        pytest.raises(ValueError, match="Hard-linked"),
        FilesystemTransaction([target]),
    ):
        pytest.fail("hard-link reconstruction admitted")
    with pytest.raises(ValueError, match="hard-linked"):
        config_io.atomic_write_text(target, "candidate")
    assert target.stat().st_ino == alias.stat().st_ino
    assert alias.read_text() == "original"


@pytest.mark.parametrize("missing_python_link", [False, True])
@pytest.mark.parametrize(
    "failure_errno",
    [
        errno.EACCES,
        errno.EPERM,
        errno.ENOTSUP,
        errno.ENOSYS,
        errno.EIO,
        errno.ENOENT,
        errno.EEXIST,
    ],
)
@pytest.mark.parametrize("android", [False, True])
def test_hardlink_fixture_capability_errors(
    tmp_path, monkeypatch, missing_python_link, failure_errno, android
):
    """Exercise the real fixture's policy without depending on link permission."""
    target = tmp_path / "file"
    target.write_text("original")
    alias = tmp_path / "alias"
    monkeypatch.setattr(sys.modules[__name__], "_android_runtime", lambda: android)

    def denied(*args):
        raise OSError(failure_errno, os.strerror(failure_errno))

    def libc_denied(*args):
        ctypes.set_errno(failure_errno)
        return -1

    if missing_python_link:
        monkeypatch.delattr(os, "link", raising=False)
        monkeypatch.setattr(
            ctypes, "CDLL", lambda *args, **kwargs: SimpleNamespace(link=libc_denied)
        )
    else:
        monkeypatch.setattr(os, "link", denied, raising=False)
    expected_skip = failure_errno in (errno.ENOTSUP, errno.ENOSYS) or (
        android and failure_errno in (errno.EACCES, errno.EPERM)
    )
    with pytest.raises(pytest.skip.Exception if expected_skip else OSError) as caught:
        _create_hardlink_fixture(target, alias)
    if not expected_skip:
        assert caught.value.errno == failure_errno
    assert target.read_text() == "original"
    assert not alias.exists()


def test_hardlink_policy_refuses_reported_multiple_links_without_mutation(
    tmp_path, monkeypatch
):
    """Mandatory portable policy test; not proof of a real hard-link alias."""
    target = tmp_path / "file"
    target.write_text("original")
    before = target.stat()
    original_lstat = Path.lstat
    original_parent_stat = integrity.BoundDirectory.stat

    def multiple_links(info):
        values = list(info)
        values[3] = 2  # st_nlink; all other stat fields retain real values.
        return os.stat_result(
            values,
            {
                "st_atime_ns": info.st_atime_ns,
                "st_mtime_ns": info.st_mtime_ns,
                "st_ctime_ns": info.st_ctime_ns,
            },
        )

    def lstat(path, *args, **kwargs):
        info = original_lstat(path, *args, **kwargs)
        return multiple_links(info) if path == target else info

    def parent_stat(parent, name):
        info = original_parent_stat(parent, name)
        if parent.witness.parent == target.parent and name == target.name:
            assert info is not None
            return multiple_links(info)
        return info

    with monkeypatch.context() as patch:
        patch.setattr(Path, "lstat", lstat)
        patch.setattr(integrity.BoundDirectory, "stat", parent_stat)
        with (
            pytest.raises(ValueError, match="Hard-linked"),
            FilesystemTransaction([target]),
        ):
            pytest.fail("hard-link reconstruction admitted")
        with pytest.raises(ValueError, match="hard-linked"):
            config_io.atomic_write_text(target, "candidate")
    after = target.stat()
    assert (
        after.st_dev,
        after.st_ino,
        after.st_mode,
        after.st_nlink,
        after.st_size,
        after.st_mtime_ns,
    ) == (
        before.st_dev,
        before.st_ino,
        before.st_mode,
        before.st_nlink,
        before.st_size,
        before.st_mtime_ns,
    )
    assert target.read_text() == "original"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("destination_exists", [False, True])
@pytest.mark.parametrize("failure_errno", [errno.EACCES, errno.EPERM])
def test_denied_atomic_link_fallback_fails_closed(
    tmp_path, monkeypatch, destination_exists, failure_errno
):
    source = tmp_path / "staged"
    destination = tmp_path / "destination"
    source.write_text("candidate")
    before = source.stat()
    if destination_exists:
        destination.write_text("independent")

    def denied(*args, **kwargs):
        raise OSError(failure_errno, os.strerror(failure_errno))

    with monkeypatch.context() as patch:
        patch.setattr(
            integrity.ctypes, "CDLL", lambda *args, **kwargs: SimpleNamespace()
        )
        patch.setattr(os, "link", denied, raising=False)
        fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with pytest.raises(PermissionError) as caught:
                integrity.rename_noreplace(fd, source.name, destination.name)
            assert caught.value.errno == failure_errno
        finally:
            os.close(fd)
    assert source.stat().st_ino == before.st_ino
    assert source.read_text() == "candidate"
    if destination_exists:
        assert destination.read_text() == "independent"
    else:
        assert not destination.exists()


@pytest.mark.parametrize("destination_exists", [False, True])
def test_no_atomic_noreplace_primitive_fails_closed(
    tmp_path, monkeypatch, destination_exists
):
    source = tmp_path / "staged"
    destination = tmp_path / "destination"
    source.write_text("candidate")
    if destination_exists:
        destination.write_text("independent")
    with monkeypatch.context() as patch:
        patch.delattr(os, "link", raising=False)
        patch.setattr(
            integrity.ctypes, "CDLL", lambda *args, **kwargs: SimpleNamespace()
        )
        fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with pytest.raises(OSError) as exc:
                integrity.rename_noreplace(fd, source.name, destination.name)
            assert exc.value.errno == errno.ENOTSUP
        finally:
            os.close(fd)
    assert source.read_text() == "candidate"
    if destination_exists:
        assert destination.read_text() == "independent"
    else:
        assert not destination.exists()


def test_candidate_create_collision_is_not_overwritten(tmp_path, monkeypatch):
    target = tmp_path / "new"
    original = integrity.rename_noreplace

    def collide(fd, source, destination):
        if destination == target.name:
            target.write_text("independent")
        return original(fd, source, destination)

    monkeypatch.setattr(integrity, "rename_noreplace", collide)
    with pytest.raises(FileExistsError):
        config_io.atomic_write_text(target, "candidate")
    assert target.read_text() == "independent"
    assert not list(tmp_path.glob(".*.tmp"))


def test_directory_sync_only_tolerates_specific_capability_errors(monkeypatch):
    def unsupported(fd):
        raise OSError(errno.EINVAL, "unsupported")

    monkeypatch.setattr(integrity.os, "fsync", unsupported)
    integrity.sync_directory(3)

    def io_failure(fd):
        raise OSError(errno.EIO, "io failure")

    monkeypatch.setattr(integrity.os, "fsync", io_failure)
    with pytest.raises(OSError, match="io failure"):
        integrity.sync_directory(3)


def test_fsync_after_metadata_failure_keeps_original(tmp_path, monkeypatch):
    target = tmp_path / "file"
    target.write_text("original")
    target.chmod(0o640)
    original = integrity.os.fsync
    seen = []

    def fail(fd):
        info = os.fstat(fd)
        # Journal fsyncs are independent durability operations. Observe the
        # actual publication candidate in the destination directory only.
        fd_path = Path(os.readlink(f"/proc/self/fd/{fd}"))
        if fd_path.parent == target.parent and fd_path.name.startswith(
            f".{target.name}."
        ):
            seen.append(stat.S_IMODE(info.st_mode))
        if stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o640:
            raise OSError(errno.EIO, "final metadata sync failed")
        return original(fd)

    monkeypatch.setattr(integrity.os, "fsync", fail)
    with pytest.raises(OSError, match="final metadata sync failed"):
        config_io.atomic_write_text(target, "new")
    assert target.read_text() == "original"
    assert seen == [0o600, 0o640]
    assert not list(tmp_path.glob(".*.tmp"))


def test_explicit_zsh_hook_edit_preserves_user_symlink(tmp_path):
    physical = tmp_path / "repo-zshrc"
    physical.write_text("# user\n")
    physical.chmod(0o640)
    link = tmp_path / ".zshrc"
    link.symlink_to(physical)
    assert zsh.install_hook(link)["installed"]
    assert link.is_symlink()
    assert stat.S_IMODE(physical.stat().st_mode) == 0o640
    assert zsh.remove_hook(link)["removed"]
    assert link.is_symlink()
    assert physical.read_text() == "# user\n"


def test_symlink_service_revalidates_published_destination(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.write_text("original")
    target = tmp_path / "link"
    other = tmp_path / "other"
    other.write_text("independent")
    original = Path.symlink_to

    def misdirect(self, target, *args, **kwargs):
        return original(self, other, *args, **kwargs)

    monkeypatch.setattr(Path, "symlink_to", misdirect)
    spec = SymlinkSpec("host", "common", "source", source, target, "file", False, False)
    result = apply_symlink_plan({"host": [spec]}, tracking_base=tmp_path / "tracking")
    assert not result["ok"]
    assert "destination changed" in result["errors"][0]["error"]
    assert not target.is_symlink()
    assert other.read_text() == "independent"


def test_concurrent_publication_collision_survives_rollback(tmp_path, monkeypatch):
    target = tmp_path / "new"
    original = integrity.rename_noreplace

    def race(fd, source, destination):
        with os.fdopen(
            os.open(
                destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd
            ),
            "wb",
        ) as stream:
            stream.write(b"external")
        original(fd, source, destination)

    monkeypatch.setattr(integrity, "rename_noreplace", race)
    with (
        pytest.raises(
            OSError, match="rollback incomplete.*External publication conflict"
        ),
        FilesystemTransaction([target]),
    ):
        config_io.atomic_write_text(target, "ours")
    assert target.read_bytes() == b"external"
    assert not list(tmp_path.glob(".*.tmp"))


def test_metadata_only_rollback_preserves_inode(tmp_path):
    target = tmp_path / "metadata"
    target.write_bytes(b"same content")
    before = target.stat()
    with pytest.raises(RuntimeError), FilesystemTransaction([target]):
        target.chmod(0o700)
        raise RuntimeError("rollback")
    assert target.stat().st_ino == before.st_ino
    assert target.stat().st_mode == before.st_mode
