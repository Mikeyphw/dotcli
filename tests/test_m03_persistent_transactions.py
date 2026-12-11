from __future__ import annotations

import subprocess
import sys

import pytest

from dotcli.asset_transactions import recover_transaction
from dotcli.transaction_journal import list_transactions
from tests.hardlink_support import require_hardlink_fallback


def crash(fixture, body):
    work, env, _ = fixture
    script = """import os, sys
from pathlib import Path
from dotcli.asset_transactions import FilesystemTransaction, transaction_move, transaction_unlink, transaction_chmod
from dotcli.config_io import atomic_write_text
from dotcli.filesystem_integrity import BoundDirectory, ParentWitness
work=Path(sys.argv[1])
""" + body
    result = subprocess.run(
        [sys.executable, "-c", script, str(work)],
        check=False,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 71, result.stderr
    rows = list_transactions()
    assert len(rows) == 1 and rows[0]["phase"] == "active", rows
    return rows[0]["id"]


def test_crash_after_atomic_file_publication_restores_metadata(crash_environment):
    work, _, root = crash_environment
    target = work / "file"
    target.write_text("private original")
    target.chmod(0o640)
    identifier = crash(
        crash_environment,
        """
with FilesystemTransaction([work/'file']):
    atomic_write_text(work/'file', 'new value')
    os._exit(71)
""",
    )
    assert target.read_text() == "new value"
    assert (root / identifier).stat().st_mode & 0o777 == 0o700
    assert all(p.stat().st_mode & 0o077 == 0 for p in (root / identifier).iterdir())
    assert recover_transaction(identifier)["phase"] == "rolled-back"
    assert target.read_text() == "private original"
    assert target.stat().st_mode & 0o777 == 0o640
    assert not list((root / identifier).glob("backup-*"))
    assert recover_transaction(identifier)["phase"] == "rolled-back"


def test_crash_after_publish_before_finish_recovers(crash_environment):
    work, _, _ = crash_environment
    target = work / "file"
    target.write_text("original")
    identifier = crash(
        crash_environment,
        """
import dotcli.asset_transactions as tx
with FilesystemTransaction([work/'file']):
    tx.mutation_finish=lambda *a: os._exit(71)
    atomic_write_text(work/'file', 'published')
""",
    )
    assert target.read_text() == "published"
    recover_transaction(identifier)
    assert target.read_text() == "original"


def test_crash_preserves_competing_change(crash_environment):
    work, _, _ = crash_environment
    target = work / "file"
    target.write_text("original")
    identifier = crash(
        crash_environment,
        """
with FilesystemTransaction([work/'file']):
    atomic_write_text(work/'file', 'ours')
    os._exit(71)
""",
    )
    target.write_text("external change")
    with pytest.raises(OSError, match="rollback incomplete"):
        recover_transaction(identifier)
    assert target.read_text() == "external change"
    assert list_transactions()[0]["phase"] == "active"


def test_nested_crash_restores_original_scaffold_and_leaves_unrelated(
    crash_environment,
):
    work, _, _ = crash_environment
    target = work / "file"
    target.write_text("original")
    identifier = crash(
        crash_environment,
        """
with FilesystemTransaction([work/'file'], collect_nested=True):
    atomic_write_text(work/'file', 'outer')
    with FilesystemTransaction([work/'file', work/'nested'/'new']):
        atomic_write_text(work/'file','inner')
        atomic_write_text(work/'nested'/'new','new')
        os._exit(71)
""",
    )
    (work / "nested" / "external").write_text("keep")
    recover_transaction(identifier)
    assert target.read_text() == "original"
    assert not (work / "nested" / "new").exists()
    assert (work / "nested" / "external").read_text() == "keep"


def test_crash_after_directory_move_recovers_original_inode(crash_environment):
    work, _, _ = crash_environment
    source = work / "directory"
    source.mkdir()
    (source / "existing").write_text("keep")
    inode = source.stat().st_ino
    identifier = crash(
        crash_environment,
        """
with FilesystemTransaction([work/'directory'], move_only=[work/'directory']) as tx:
    tx.move_aside(work/'directory', work/'backup')
    with BoundDirectory(ParentWitness.capture(work)) as parent:
        parent.create_symlink('directory', work/'missing')
    os._exit(71)
""",
    )
    assert source.is_symlink()
    recover_transaction(identifier)
    assert source.stat().st_ino == inode
    assert (source / "existing").read_text() == "keep"
    assert not (work / "backup").exists()


def test_crash_rename_unlink_and_mode_recovery(crash_environment):
    work, _, _ = crash_environment
    for name in ("source", "removed", "mode"):
        (work / name).write_text(name)
    (work / "mode").chmod(0o600)
    identifier = crash(
        crash_environment,
        """
with FilesystemTransaction([work/'source', work/'destination', work/'removed', work/'mode']):
    transaction_move(work/'source', work/'destination')
    transaction_unlink(work/'removed')
    transaction_chmod(work/'mode', 0o700)
    os._exit(71)
""",
    )
    recover_transaction(identifier)
    assert (work / "source").read_text() == "source"
    assert not (work / "destination").exists()
    assert (work / "removed").read_text() == "removed"
    assert (work / "mode").stat().st_mode & 0o777 == 0o600


def test_tampered_backup_refuses_without_mutation(crash_environment):
    work, _, root = crash_environment
    target = work / "file"
    target.write_text("original")
    identifier = crash(
        crash_environment,
        """
with FilesystemTransaction([work/'file']):
    atomic_write_text(work/'file','new')
    os._exit(71)
""",
    )
    (backup,) = (root / identifier).glob("backup-*.json")
    backup.write_text("invalid")
    with pytest.raises(ValueError, match="backup integrity mismatch"):
        recover_transaction(identifier)
    assert target.read_text() == "new"


def test_live_owner_cannot_be_recovered(crash_environment):
    from dotcli.asset_transactions import FilesystemTransaction

    work, _, _ = crash_environment
    with FilesystemTransaction([work / "file"]) as tx:
        identifier = tx._journal.state["id"]
        assert list_transactions() == [{"id": identifier, "phase": "running"}]
        with pytest.raises(BlockingIOError):
            recover_transaction(identifier)
        tx.commit()
    assert list_transactions()[0]["phase"] == "committed"


def test_terminal_reopen_finishes_interrupted_backup_cleanup(crash_environment):
    from dotcli.asset_transactions import FilesystemTransaction

    work, _, root = crash_environment
    with FilesystemTransaction([work / "file"]) as tx:
        identifier = tx._journal.state["id"]
        tx.commit()
    leftover = root / identifier / "backup-00000000.json"
    leftover.write_text("private leftover")
    assert list_transactions()[0]["phase"] == "committed"
    assert leftover.exists(), "listing must not mutate recovery evidence"
    assert recover_transaction(identifier)["phase"] == "committed"
    assert not leftover.exists()


@pytest.mark.parametrize("operation", ["move-aside", "move", "publication"])
@pytest.mark.parametrize("boundary", ["after-link", "after-unlink"])
def test_hardlink_fallback_crash_window(crash_environment, operation, boundary):
    work, _, _ = crash_environment
    source = work / "source"
    source.write_text("original")
    original_inode = source.stat().st_ino
    require_hardlink_fallback(work)
    # Force the real hard-link fallback. Exit immediately after the real
    # link/unlink syscall, without unwinding the transaction or Python finally.
    setup = f"""
import dotcli.filesystem_integrity as integrity
class NoRename:
    pass
integrity.ctypes.CDLL = lambda *a, **k: NoRename()
real_link, real_unlink = os.link, os.unlink
linked = False
def crash_link(src, dst, **kwargs):
    global linked
    result = real_link(src, dst, **kwargs)
    linked = True
    if {boundary!r} == 'after-link':
        os._exit(71)
    return result
def crash_unlink(name, **kwargs):
    result = real_unlink(name, **kwargs)
    if linked and {boundary!r} == 'after-unlink':
        os._exit(71)
    return result
os.link, os.unlink = crash_link, crash_unlink
"""
    bodies = {
        "move-aside": "with FilesystemTransaction([work/'source']) as tx:\n    tx.move_aside(work/'source',work/'backup')\n",
        "move": "with FilesystemTransaction([work/'source',work/'destination']):\n    transaction_move(work/'source',work/'destination')\n",
        "publication": "with FilesystemTransaction([work/'destination']):\n    atomic_write_text(work/'destination','new')\n",
    }
    identifier = crash(crash_environment, setup + bodies[operation])
    assert recover_transaction(identifier)["phase"] == "rolled-back"
    assert source.read_text() == "original"
    assert source.stat().st_nlink == 1
    if operation != "move" or boundary == "after-link":
        assert source.stat().st_ino == original_inode
    assert not (work / "destination").exists()
    assert not (work / "backup").exists()
    assert not list(work.glob(".*.tmp"))


def test_hardlink_fallback_conflict_preserves_both_names(crash_environment):
    work, _, _ = crash_environment
    source, backup = work / "source", work / "backup"
    source.write_text("original")
    require_hardlink_fallback(work)
    identifier = crash(
        crash_environment,
        """
import dotcli.filesystem_integrity as integrity
class NoRename:
    pass
integrity.ctypes.CDLL=lambda *a, **k: NoRename()
real_link=os.link
def crash_link(src,dst,**kwargs):
    real_link(src,dst,**kwargs)
    os._exit(71)
os.link=crash_link
with FilesystemTransaction([work/'source']) as tx:
    tx.move_aside(work/'source',work/'backup')
""",
    )
    backup.write_text("competing edit")
    with pytest.raises(OSError, match="Hard-link fallback incomplete"):
        recover_transaction(identifier)
    assert source.read_text() == backup.read_text() == "competing edit"
    assert source.stat().st_ino == backup.stat().st_ino
