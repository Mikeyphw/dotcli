from __future__ import annotations

import os
import select
import subprocess
import sys
from contextlib import contextmanager

import pytest

from dotcli.asset_transactions import FilesystemTransaction, recover_transaction
from dotcli.config_io import atomic_write_text
from dotcli.resource_locks import ResourceBusyError
from dotcli.transaction_journal import list_transactions
from tests.hardlink_support import real_hardlink
from tests.test_m03_persistent_transactions import crash


@contextmanager
def owner(fixture, setup):
    work, env, _ = fixture
    script = (
        """import sys
from pathlib import Path
from dotcli.asset_transactions import FilesystemTransaction
from dotcli.config_io import atomic_write_text
work=Path(sys.argv[1])
"""
        + setup
        + """
    print(tx._journal.state['id'], flush=True)
    sys.stdin.readline()
    tx.commit()
"""
    )
    process = subprocess.Popen(
        [sys.executable, "-c", script, str(work)],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert select.select([process.stdout], [], [], 10)[
            0
        ], "owner did not become ready"
        identifier = process.stdout.readline().strip()
        assert len(identifier) == 32, (
            process.stderr.read() if process.poll() is not None else identifier
        )
        yield process, identifier
    finally:
        if process.poll() is None:
            process.stdin.write("release\n")
            process.stdin.flush()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                pytest.fail("owner did not terminate")
        process.stdin.close()
        process.stdout.close()
        process.stderr.close()


def test_cross_process_overlap_and_disjoint_progress(crash_environment):
    work, _, _ = crash_environment
    target, other = work / "file", work / "file-other"
    target.write_text("original")
    with owner(crash_environment, "with FilesystemTransaction([work/'file']) as tx:"):
        with pytest.raises(ResourceBusyError, match="Resource reserved"):
            atomic_write_text(target, "must not write")
        atomic_write_text(other, "independent")
        assert other.read_text() == "independent"
        assert target.read_text() == "original"
    atomic_write_text(target, "released")
    assert target.read_text() == "released"


def test_directory_overlap_and_missing_parent(crash_environment):
    work, _, _ = crash_environment
    (work / "directory").mkdir()
    with (
        owner(
            crash_environment,
            "with FilesystemTransaction([], directories=[work/'directory']) as tx:",
        ),
        pytest.raises(ResourceBusyError),
    ):
        atomic_write_text(work / "directory" / "child", "no")
    with owner(
        crash_environment, "with FilesystemTransaction([work/'missing'/'first']) as tx:"
    ):
        with pytest.raises(ResourceBusyError):
            atomic_write_text(work / "missing" / "second", "no")
        assert not (work / "missing").exists()


def test_physical_parent_alias_cannot_bypass_reservation(crash_environment):
    work, _, _ = crash_environment
    (work / "real").mkdir()
    (work / "alias").symlink_to(work / "real", target_is_directory=True)
    with owner(
        crash_environment, "with FilesystemTransaction([work/'real'/'file']) as tx:"
    ):
        with pytest.raises(ResourceBusyError):
            atomic_write_text(work / "alias" / "file", "no")
        assert not (work / "real" / "file").exists()


def test_hardlink_alias_conflicts_even_with_different_names(crash_environment):
    work, _, _ = crash_environment
    target, alias = work / "file", work / "alias"
    target.write_text("original")
    real_hardlink(target, alias)
    with (
        owner(
            crash_environment,
            "with FilesystemTransaction([work/'file'], move_only=[work/'file']) as tx:",
        ),
        pytest.raises(ResourceBusyError),
        FilesystemTransaction([alias], move_only=[alias]),
    ):
        pytest.fail("hard-link alias reservation bypassed")
    assert alias.stat().st_ino == target.stat().st_ino


def test_inode_reservation_refuses_reported_alias_without_real_link(
    crash_environment, monkeypatch
):
    """Mandatory metadata-path regression when real hard links are unavailable."""
    from pathlib import Path

    from dotcli.resource_locks import check_reservations, resource

    work, _, root = crash_environment
    target, alias = work / "file", work / "alias"
    target.write_text("original")
    alias.write_text("independent")
    with owner(
        crash_environment,
        "with FilesystemTransaction([work/'file'], move_only=[work/'file']) as tx:",
    ):
        original = Path.lstat
        target_info = original(target)

        def alias_identity(path):
            if path == alias:
                return target_info
            return original(path)

        with monkeypatch.context() as patch:
            patch.setattr(Path, "lstat", alias_identity)
            with pytest.raises(ResourceBusyError):
                check_reservations(root, "new-request", [resource(alias)])
    assert target.read_text() == "original"
    assert alias.read_text() == "independent"
    assert target.stat().st_ino != alias.stat().st_ino


def test_dead_owner_reservation_requires_recovery(crash_environment):
    work, _, _ = crash_environment
    target = work / "file"
    target.write_text("original")
    identifier = crash(
        crash_environment,
        """
with FilesystemTransaction([work/'file']):
    atomic_write_text(work/'file','interrupted')
    os._exit(71)
""",
    )
    with pytest.raises(ResourceBusyError):
        atomic_write_text(target, "no")
    assert target.read_text() == "interrupted"
    assert recover_transaction(identifier)["phase"] == "rolled-back"
    assert target.read_text() == "original"
    atomic_write_text(target, "new")
    assert target.read_text() == "new"


def test_dynamic_nested_reservation_is_held_until_outer_commit(crash_environment):
    work, _, _ = crash_environment
    with (
        owner(
            crash_environment,
            """with FilesystemTransaction([], collect_nested=True) as tx:
    with FilesystemTransaction([work/'nested']) as nested:
        atomic_write_text(work/'nested','inner')
        nested.commit()""",
        ),
        pytest.raises(ResourceBusyError),
    ):
        atomic_write_text(work / "nested", "no")
    assert (work / "nested").read_text() == "inner"
    atomic_write_text(work / "nested", "released")


def test_external_precondition_conflict_preserves_competing_bytes(crash_environment):
    work, _, _ = crash_environment
    target = work / "file"
    target.write_text("original")
    with (
        pytest.raises(OSError, match="rollback incomplete"),
        FilesystemTransaction([target]),
    ):
        target.write_text("outside transaction")
        atomic_write_text(target, "ours")
    assert target.read_text() == "outside transaction"
    assert list_transactions()[0]["phase"] == "active"


def test_failed_acquisition_does_not_leak_disjoint_reservation(crash_environment):
    work, _, _ = crash_environment
    with owner(crash_environment, "with FilesystemTransaction([work/'held']) as tx:"):
        with (
            pytest.raises(ResourceBusyError),
            FilesystemTransaction([work / "free", work / "held"]),
        ):
            pytest.fail("overlapping batch admitted")
        atomic_write_text(work / "free", "free")
    assert (work / "free").read_text() == "free"


@pytest.mark.skipif(not hasattr(os, "fork"), reason="requires POSIX fork")
def test_fork_cannot_inherit_parent_mutation_authority(crash_environment):
    work, _, _ = crash_environment
    target = work / "file"
    target.write_text("original")
    with FilesystemTransaction([target], collect_nested=True) as tx:
        child = os.fork()
        if child == 0:
            try:
                try:
                    atomic_write_text(target, "forbidden")
                except ResourceBusyError:
                    os._exit(0)
                os._exit(2)
            # every unexpected fork-child error must exit nonzero
            except BaseException:  # noqa: BLE001
                os._exit(3)
        _, status = os.waitpid(child, 0)
        assert os.waitstatus_to_exitcode(status) == 0
        assert target.read_text() == "original"
        atomic_write_text(target, "parent")
        tx.commit()
    assert target.read_text() == "parent"


def test_copied_context_in_thread_cannot_reuse_owner_lease(crash_environment):
    from concurrent.futures import ThreadPoolExecutor
    from contextvars import copy_context

    work, _, _ = crash_environment
    target = work / "file"
    target.write_text("original")
    with FilesystemTransaction([target], collect_nested=True) as tx:
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(copy_context().run, atomic_write_text, target, "no")
            with pytest.raises(ResourceBusyError):
                result.result(timeout=10)
        assert target.read_text() == "original"
        tx.commit()


def test_cli_inspection_and_recovery_use_same_reservations(crash_environment):
    import json

    work, env, _ = crash_environment
    target = work / "file"
    target.write_text("original")
    identifier = crash(
        crash_environment,
        """
with FilesystemTransaction([work/'file']):
    atomic_write_text(work/'file','interrupted')
    os._exit(71)
""",
    )
    env = dict(env, NO_COLOR="1", FORCE_COLOR="0", TERM="dumb")
    command = [sys.executable, "-m", "dotcli", "transaction"]
    listed = subprocess.run(
        command + ["list"],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert listed.returncode == 0, listed.stderr
    assert json.loads(listed.stdout)[0]["id"] == identifier
    refused = subprocess.run(
        command + ["recover", identifier],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert refused.returncode != 0
    assert target.read_text() == "interrupted"
    restored = subprocess.run(
        command + ["recover", identifier, "--yes"],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert restored.returncode == 0, restored.stderr
    assert json.loads(restored.stdout)["phase"] == "rolled-back"
    assert target.read_text() == "original"


@pytest.mark.parametrize("commit", [False, True])
def test_competing_change_after_managed_publication_is_never_rolled_back(
    crash_environment, commit
):
    work, _, _ = crash_environment
    target = work / "file"
    target.write_text("original")
    with (
        pytest.raises(
            OSError, match="rollback incomplete.*External publication conflict"
        ),
        FilesystemTransaction([target]) as tx,
    ):
        atomic_write_text(target, "ours")
        target.write_text("competing update")
        if commit:
            tx.commit()
        else:
            raise RuntimeError("late failure")
    assert target.read_text() == "competing update"
    assert list_transactions()[0]["phase"] == "active"
