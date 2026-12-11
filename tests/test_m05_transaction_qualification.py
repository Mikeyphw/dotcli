"""Qualification at actual syscall and durable journal failure boundaries."""

from __future__ import annotations

import errno
import os
import signal
import subprocess
import sys

import pytest

from dotcli.asset_transactions import (
    FilesystemTransaction,
    ensure_transaction_directory,
    recover_transaction,
)
from dotcli.config_io import atomic_write_text
from dotcli.resource_locks import ResourceBusyError
from dotcli.transaction_journal import list_transactions
from tests.test_m03_persistent_transactions import crash


@pytest.mark.parametrize("failure", [errno.ENOSPC, errno.EDQUOT, errno.EACCES])
@pytest.mark.parametrize("operation", ["file", "directory", "symlink"])
def test_staging_creation_failure_releases_only_uncreated_candidate(
    crash_environment, monkeypatch, failure, operation
):
    from dotcli.filesystem_integrity import BoundDirectory, ParentWitness

    work, _, root = crash_environment
    target = work / "target"
    if operation == "file":
        target.write_text("original")
    real_open, real_mkdir, real_symlink = os.open, os.mkdir, os.symlink

    def reject(fn):
        def wrapped(path, *args, **kwargs):
            if (kwargs.get("dir_fd") is not None and str(path).endswith(".tmp")) or (
                operation == "symlink"
                and str(path).startswith("/proc/self/fd/")
                and str(path).endswith(".tmp")
            ):
                raise OSError(failure, os.strerror(failure))
            return fn(path, *args, **kwargs)

        return wrapped

    # Scope the fault to filesystem candidates, not journal writes.
    if operation == "file":
        monkeypatch.setattr(os, "open", reject(real_open))
        monkeypatch.setattr(os, "supports_dir_fd", os.supports_dir_fd | {os.open})
    elif operation == "directory":
        monkeypatch.setattr(os, "mkdir", reject(real_mkdir))
    else:
        # os.symlink's first argument is source, second is destination.
        def symlink(source, destination, *args, **kwargs):
            if str(destination).endswith(".tmp"):
                raise OSError(failure, os.strerror(failure))
            return real_symlink(source, destination, *args, **kwargs)

        monkeypatch.setattr(os, "symlink", symlink)

    with pytest.raises(OSError) as exc:
        if operation == "file":
            atomic_write_text(target, "changed")
        elif operation == "directory":
            ensure_transaction_directory(target)
        else:
            with FilesystemTransaction([target]) as tx:
                with BoundDirectory(ParentWitness.capture(work)) as parent:
                    parent.create_symlink(target.name, work / "source")
                tx.commit()
    assert exc.value.errno == failure
    if operation == "file":
        assert target.read_text() == "original"
    else:
        assert not os.path.lexists(target)
    assert not list(work.glob(".*.tmp"))
    assert all(row["phase"] == "rolled-back" for row in list_transactions())
    assert not list(root.glob("*/backup-*.json"))


@pytest.mark.parametrize(
    "boundary", ["before-replace", "after-replace", "after-finish", "after-commit"]
)
def test_sigkill_publication_boundaries(crash_environment, boundary):
    work, env, root = crash_environment
    target = work / "target"
    target.write_text("before")
    target.chmod(0o640)
    sibling = work / "sibling"
    sibling.write_text("untouched")
    script = r"""
import os, signal, sys
from pathlib import Path
from dotcli.asset_transactions import FilesystemTransaction
from dotcli.config_io import atomic_write_text
from dotcli.filesystem_integrity import BoundDirectory
from dotcli.transaction_journal import TransactionJournal
import dotcli.asset_transactions as tx
work=Path(sys.argv[1]); boundary=sys.argv[2]
def die(): os.kill(os.getpid(), signal.SIGKILL)
real_replace=os.replace
real_finish=tx.mutation_finish
real_close=TransactionJournal.close
def replace(src, dst, *a, **kw):
    if dst == 'target' and kw.get('dst_dir_fd') is not None:
        if boundary == 'before-replace': die()
        result=real_replace(src,dst,*a,**kw)
        if boundary == 'after-replace': die()
        return result
    return real_replace(src,dst,*a,**kw)
def finish(paths):
    result=real_finish(paths)
    if boundary == 'after-finish' and work/'target' in paths: die()
    return result
def close(self, phase=None, **kw):
    result=real_close(self, phase, **kw)
    if boundary == 'after-commit' and phase == 'committed': die()
    return result
os.replace=replace; tx.mutation_finish=finish; TransactionJournal.close=close
with FilesystemTransaction([work/'target']) as transaction:
    atomic_write_text(work/'target','after')
    transaction.commit()
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(work), boundary],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == -signal.SIGKILL, result.stderr
    (row,) = list_transactions()
    identifier = row["id"]
    if boundary == "after-commit":
        assert row["phase"] == "committed"
        assert recover_transaction(identifier)["phase"] == "committed"
        assert target.read_text() == "after"
    else:
        assert row["phase"] == "active"
        with pytest.raises(ResourceBusyError):
            atomic_write_text(target, "blocked")
        assert recover_transaction(identifier)["phase"] == "rolled-back"
        assert recover_transaction(identifier)["phase"] == "rolled-back"
        assert target.read_text() == "before"
    assert target.stat().st_mode & 0o777 == 0o640
    assert sibling.read_text() == "untouched"
    assert not list(work.glob(".*.tmp"))
    assert not list((root / identifier).glob("backup-*.json"))


def test_recovery_can_itself_be_interrupted_after_restore(crash_environment):
    work, env, root = crash_environment
    for name in ("a", "b"):
        (work / name).write_text("original-" + name)
    identifier = crash(
        crash_environment,
        """
with FilesystemTransaction([work/'a',work/'b']):
    atomic_write_text(work/'a','new-a')
    atomic_write_text(work/'b','new-b')
    os._exit(71)
""",
    )
    script = r"""
import os, signal, sys
import dotcli.asset_transactions as tx
real = tx.mutation_finish
def finish(paths):
    real(paths)
    if any(p.name == 'b' for p in paths):
        os.kill(os.getpid(), signal.SIGKILL)
tx.mutation_finish = finish
tx.recover_transaction(sys.argv[1])
"""
    result = subprocess.run(
        [sys.executable, "-c", script, identifier],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == -signal.SIGKILL, result.stderr
    assert (work / "b").read_text() == "original-b"
    assert (work / "a").read_text() == "new-a"
    assert recover_transaction(identifier)["phase"] == "rolled-back"
    assert (work / "a").read_text() == "original-a"
    assert (work / "b").read_text() == "original-b"
    assert not list((root / identifier).glob("backup-*.json"))


@pytest.mark.parametrize("failure", [errno.ENOSPC, errno.EIO, errno.EACCES])
def test_failed_backup_publication_prevents_any_target_write(
    crash_environment, monkeypatch, failure
):
    from dotcli import transaction_journal as journal

    work, _, root = crash_environment
    target = work / "target"
    target.write_text("original")
    original = target.stat()
    real = journal._atomic_private

    def reject_backup(path, data):
        if path.name.startswith("backup-"):
            raise OSError(failure, os.strerror(failure))
        return real(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(journal, "_atomic_private", reject_backup)
        with pytest.raises(OSError) as exc:
            atomic_write_text(target, "must not appear")
        assert exc.value.errno == failure
    assert target.read_text() == "original"
    assert target.stat().st_ino == original.st_ino
    assert all(row["phase"] == "rolled-back" for row in list_transactions())
    assert not list(root.glob("*/backup-*.json"))
    atomic_write_text(target, "retry succeeded")
    assert target.read_text() == "retry succeeded"


@pytest.mark.parametrize(
    "operation", ["file", "directory", "symlink", "symlink-restore"]
)
def test_identity_journal_write_failure_cleans_exact_candidate(
    crash_environment, monkeypatch, operation
):
    from dotcli.filesystem_integrity import (
        BoundDirectory,
        FileMetadata,
        ParentWitness,
        publish_symlink,
    )
    from dotcli.transaction_journal import TransactionJournal

    work, _, root = crash_environment
    target = work / "target"
    if operation == "file":
        target.write_text("original")
    elif operation == "symlink-restore":
        (work / "sample").symlink_to("original-target")
        metadata = FileMetadata.capture(work / "sample", (work / "sample").lstat())
    real_save = TransactionJournal.save
    injected = False

    def reject_once(self):
        nonlocal injected
        if not injected and any(
            row["identity"] is not None for row in self.state["staged"].values()
        ):
            injected = True
            raise OSError(errno.ENOSPC, "injected journal identity persistence failure")
        return real_save(self)

    with monkeypatch.context() as patch:
        patch.setattr(TransactionJournal, "save", reject_once)
        with pytest.raises(OSError) as exc:
            if operation == "file":
                atomic_write_text(target, "changed")
            elif operation == "directory":
                ensure_transaction_directory(target)
            elif operation == "symlink-restore":
                publish_symlink(
                    target, "original-target", metadata, ParentWitness.capture(work)
                )
            else:
                with FilesystemTransaction([target]) as tx:
                    with BoundDirectory(ParentWitness.capture(work)) as parent:
                        parent.create_symlink("target", work / "source")
                    tx.commit()
        assert exc.value.errno == errno.ENOSPC
    assert injected
    if operation == "file":
        assert target.read_text() == "original"
    else:
        assert not os.path.lexists(target)
    assert not list(work.glob(".*.tmp"))
    assert all(row["phase"] == "rolled-back" for row in list_transactions())
    assert not list(root.glob("*/backup-*.json"))


def test_external_staging_collision_preserves_unknown_object(
    crash_environment, monkeypatch
):
    from dotcli import filesystem_integrity as integrity

    work, _, root = crash_environment
    target = work / "target"
    target.write_text("original")
    temporary = work / (".target." + "ab" * 12 + ".tmp")
    temporary.write_text("competing data")
    with monkeypatch.context() as patch:
        patch.setattr(integrity.secrets, "token_hex", lambda n: "ab" * n)
        with pytest.raises(OSError, match="unresolved publication evidence"):
            atomic_write_text(target, "must not appear")
    assert target.read_text() == "original"
    assert temporary.read_text() == "competing data"
    (row,) = list_transactions()
    assert row["phase"] == "active"
    assert (root / row["id"] / "journal.json").exists()
    with pytest.raises(OSError, match="Unverified staged object"):
        recover_transaction(row["id"])
    assert temporary.read_text() == "competing data"
    with pytest.raises(ResourceBusyError):
        atomic_write_text(target, "still blocked")
    # The owner separately resolves the competing file; recovery never deletes it.
    temporary.rename(work / "kept-competitor")
    assert recover_transaction(row["id"])["phase"] == "rolled-back"
    assert (work / "kept-competitor").read_text() == "competing data"
    assert target.read_text() == "original"
