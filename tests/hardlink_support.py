"""Capability-scoped real hard-link test fixtures (never skip hosted coverage)."""

import errno
import os
import sys
from pathlib import Path

import pytest

_CAPABILITY_ERRORS = {
    errno.EACCES,
    errno.EPERM,
    errno.ENOSYS,
    errno.ENOTSUP,
    errno.EOPNOTSUPP,
}


def android_local() -> bool:
    return not os.environ.get("CI") and (
        sys.platform == "android"
        or "/com.termux/" in sys.executable
        or hasattr(sys, "getandroidapilevel")
    )


def real_hardlink(source: Path, alias: Path) -> None:
    """Exercise the same directory-relative syscall as the production fallback."""
    assert source.parent == alias.parent
    assert not alias.exists() and not alias.is_symlink()
    before = source.stat()
    fd = os.open(source.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            os.link(
                source.name,
                alias.name,
                src_dir_fd=fd,
                dst_dir_fd=fd,
                follow_symlinks=False,
            )
        except (AttributeError, NotImplementedError, OSError) as exc:
            if not android_local() or (
                isinstance(exc, OSError) and exc.errno not in _CAPABILITY_ERRORS
            ):
                raise
            assert not alias.exists() and not alias.is_symlink()
            after = source.stat()
            assert (after.st_dev, after.st_ino, after.st_nlink) == (
                before.st_dev,
                before.st_ino,
                before.st_nlink,
            )
            pytest.skip(
                f"PENDING_EXTERNAL_REAL_HARDLINK: Android directory-relative link unavailable ({type(exc).__name__}, errno={getattr(exc, 'errno', None)})"
            )
    finally:
        os.close(fd)
    after, linked = source.stat(), alias.stat()
    assert (after.st_dev, after.st_ino) == (linked.st_dev, linked.st_ino)
    assert after.st_nlink == linked.st_nlink == before.st_nlink + 1


def require_hardlink_fallback(directory: Path) -> None:
    """Probe an owned regular file on the exact filesystem, then remove it."""
    import tempfile

    with tempfile.TemporaryDirectory(
        prefix="link-capability-", dir=directory
    ) as folder:
        source = Path(folder) / "source"
        source.write_text("probe")
        real_hardlink(source, Path(folder) / "alias")
