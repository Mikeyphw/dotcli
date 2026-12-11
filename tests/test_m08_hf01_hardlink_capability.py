"""Real capability checks and mandatory fallback refusal on every platform."""

import errno
import os
from types import SimpleNamespace

import pytest

from dotcli import filesystem_integrity as integrity
from dotcli.asset_transactions import FilesystemTransaction
from dotcli.config_io import atomic_write_text
from dotcli.transaction_journal import list_transactions
from tests import hardlink_support


@pytest.mark.parametrize("failure", [errno.EPERM, errno.ENOTSUP, None])
@pytest.mark.parametrize("destination_exists", [False, True])
def test_no_link_transaction_preserves_source(
    tmp_path, monkeypatch, failure, destination_exists
):
    target = tmp_path / "target"
    if destination_exists:
        target.write_text("original")
    before = target.stat() if destination_exists else None
    with monkeypatch.context() as patch:
        patch.setattr(integrity.ctypes, "CDLL", lambda *a, **k: SimpleNamespace())
        if failure is None:
            patch.delattr(os, "link", raising=False)
        else:

            def unavailable(*args, **kwargs):
                raise OSError(failure, os.strerror(failure))

            patch.setattr(os, "link", unavailable, raising=False)
        # Force refusal only in the real leaf publication, not journal writes.
        # Existing destination replacement uses another safe primitive.
        if destination_exists:
            source = tmp_path / "source"
            source.write_text("candidate")
            fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
            try:
                with pytest.raises(OSError):
                    integrity.rename_noreplace(fd, source.name, target.name)
            finally:
                os.close(fd)
            assert source.read_text() == "candidate"
        else:
            with pytest.raises(OSError), FilesystemTransaction([target]) as tx:
                atomic_write_text(target, "candidate")
                tx.commit()
    if before:
        assert (
            target.read_text() == "original" and target.stat().st_ino == before.st_ino
        )
    else:
        assert not target.exists()
    assert not list(tmp_path.glob(".*.tmp"))
    assert all(
        row["phase"] in ("rolled-back", "committed") for row in list_transactions()
    )


@pytest.mark.parametrize("failure", [errno.EPERM, errno.ENOTSUP, None])
def test_capability_skip_requires_local_android(tmp_path, monkeypatch, failure):
    source, alias = tmp_path / "source", tmp_path / "alias"
    source.write_text("original")
    if failure is None:
        monkeypatch.delattr(os, "link", raising=False)
    else:

        def unavailable(*args, **kwargs):
            raise OSError(failure, os.strerror(failure))

        monkeypatch.setattr(os, "link", unavailable, raising=False)
    monkeypatch.setattr(hardlink_support, "android_local", lambda: True)
    with pytest.raises(pytest.skip.Exception, match="PENDING_EXTERNAL_REAL_HARDLINK"):
        hardlink_support.real_hardlink(source, alias)
    assert not alias.exists() and source.stat().st_nlink == 1
    monkeypatch.setattr(hardlink_support, "android_local", lambda: False)
    with pytest.raises((AttributeError, OSError)):
        hardlink_support.real_hardlink(source, alias)


def test_unexpected_link_error_never_skips(tmp_path, monkeypatch):
    source, alias = tmp_path / "source", tmp_path / "alias"
    source.write_text("original")
    monkeypatch.setattr(hardlink_support, "android_local", lambda: True)

    def io_failure(*args, **kwargs):
        raise OSError(errno.EIO, "unexpected")

    monkeypatch.setattr(os, "link", io_failure, raising=False)
    with pytest.raises(OSError) as error:
        hardlink_support.real_hardlink(source, alias)
    assert error.value.errno == errno.EIO
