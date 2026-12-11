"""Optimistic configuration revisions within native mutation reservations.

The revision is never persisted or emitted: it binds a stable read to its
later publication, while the transaction journal remains the writer authority.
"""

from __future__ import annotations

import hashlib
import os
import stat
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ManifestValueError
from .filesystem_integrity import fingerprint, open_regular

MAX_REVISION_BYTES = 8 * 1024 * 1024


class ConfigurationConflict(ManifestValueError):
    """A configuration changed since it was read; reload and retry."""


@dataclass(frozen=True)
class ConfigRevision:
    path: Path
    identity: tuple[int, ...] | None
    digest: bytes | None = field(repr=False)


_revisions: ContextVar[
    tuple[int, dict[Path, ConfigRevision], dict[Path, frozenset[str]]] | None
] = ContextVar("dotcli_config_revisions", default=None)


def _active() -> dict[Path, ConfigRevision] | None:
    value = _revisions.get()
    return value[1] if value is not None and value[0] == os.getpid() else None


@contextmanager
def configuration_revision_scope():
    """Bind reads to writes, sharing a revision set only in nested operations."""
    if _active() is not None:
        yield
        return
    token = _revisions.set((os.getpid(), {}, {}))
    try:
        yield
    finally:
        _revisions.reset(token)


def _conflict(path: Path) -> ConfigurationConflict:
    from .asset_transactions import mark_mutation_conflict

    mark_mutation_conflict(path)
    return ConfigurationConflict(
        f"Configuration changed since read: {path}; reload and retry"
    )


def read_revision(path: Path) -> tuple[ConfigRevision, bytes | None]:
    """Read one bounded, stable regular file, including an absent revision."""
    path = Path(os.path.abspath(path))
    try:
        before = path.lstat()
    except FileNotFoundError:
        return ConfigRevision(path, None, None), None
    if not stat.S_ISREG(before.st_mode):
        raise ManifestValueError(f"Configuration is not a regular file: {path}")
    try:
        fd = open_regular(path, before)
        try:
            with os.fdopen(os.dup(fd), "rb") as stream:
                raw = stream.read(MAX_REVISION_BYTES + 1)
            if fingerprint(os.fstat(fd)) != fingerprint(before):
                raise _conflict(path)
            if fingerprint(path.lstat()) != fingerprint(before):
                raise _conflict(path)
        finally:
            os.close(fd)
    except FileNotFoundError:
        raise _conflict(path) from None
    if len(raw) > MAX_REVISION_BYTES:
        raise ManifestValueError(f"Configuration exceeds size limit in {path}")
    return ConfigRevision(path, fingerprint(before), hashlib.sha256(raw).digest()), raw


def observe_revision(revision: ConfigRevision) -> None:
    active = _active()
    if active is not None:
        previous = active.setdefault(revision.path, revision)
        if previous != revision:
            raise _conflict(revision.path)


def observe_config(path: Path) -> bytes | None:
    revision, raw = read_revision(path)
    observe_revision(revision)
    return raw


def configuration_exists(path: Path) -> bool:
    """Remember absence as well as presence inside a live operation."""
    if _active() is None:
        return path.exists()
    return observe_config(path) is not None


def verify_revision(revision: ConfigRevision) -> None:
    try:
        current, _ = read_revision(revision.path)
    except (OSError, ManifestValueError):
        raise _conflict(revision.path) from None
    if current != revision:
        raise _conflict(revision.path)


def _inventory(directory: Path) -> frozenset[str]:
    try:
        info = directory.lstat()
    except FileNotFoundError:
        return frozenset()
    if not stat.S_ISDIR(info.st_mode):
        raise ManifestValueError(
            f"Configuration fragment directory is unsafe: {directory}"
        )
    return frozenset(p.name for p in directory.glob("*.yaml"))


def _inventories() -> dict[Path, frozenset[str]] | None:
    binding = _revisions.get()
    return binding[2] if binding is not None and binding[0] == os.getpid() else None


def configuration_fragments(directory: Path) -> list[Path]:
    """Bind the host-fragment membership, including an empty directory."""
    inventories = _inventories()
    if inventories is None:
        return sorted(directory.glob("*.yaml"))
    directory = Path(os.path.abspath(directory))
    names = _inventory(directory)
    if inventories.setdefault(directory, names) != names:
        raise _conflict(directory)
    return [directory / name for name in sorted(names)]


def observe_existing_bytes(path: Path, info, raw: bytes) -> None:
    """Observe bytes from a stricter domain reader without weakening its checks."""
    if _active() is None:
        return
    path = Path(os.path.abspath(path))
    try:
        if fingerprint(path.lstat()) != fingerprint(info):
            raise _conflict(path)
    except FileNotFoundError:
        raise _conflict(path) from None
    observe_revision(
        ConfigRevision(path, fingerprint(info), hashlib.sha256(raw).digest())
    )


def observe_absence(path: Path) -> None:
    if _active() is not None:
        revision, raw = read_revision(path)
        if raw is not None:
            raise _conflict(revision.path)
        observe_revision(revision)


def verify_observed(paths) -> None:
    active = _active()
    if active is not None:
        for path in paths:
            absolute = Path(os.path.abspath(path))
            revision = active.get(absolute)
            if revision is not None:
                verify_revision(revision)
            inventories = _inventories() or {}
            if (
                absolute.parent in inventories
                and absolute.suffix == ".yaml"
                and _inventory(absolute.parent) != inventories[absolute.parent]
            ):
                raise _conflict(absolute.parent)


def verify_native_postimage(path: Path, observed: dict, allowed: list[dict]) -> None:
    """Never advance a revision to an unrelated native postimage."""
    active = _active()
    if (
        active is not None
        and Path(os.path.abspath(path)) in active
        and observed != allowed[-1]
    ):
        raise _conflict(path)


def refresh_published(paths, *, rolling_back: bool = False, postimages=None) -> None:
    """Advance only observed paths after native publication or rollback."""
    active = _active()
    if active is not None:
        for path in paths:
            absolute = Path(os.path.abspath(path))
            if absolute in active:
                try:
                    revision, _ = read_revision(absolute)
                    if postimages and absolute in postimages:
                        recorded = postimages[absolute]
                        if recorded["kind"] == "absent":
                            if revision.identity is not None:
                                raise _conflict(absolute)
                        elif (
                            revision.identity is None
                            or revision.digest.hex() != recorded["sha256"]
                            or list(revision.identity[:2]) != recorded["identity"]
                        ):
                            raise _conflict(absolute)
                    active[absolute] = revision
                except (OSError, ManifestValueError):
                    raise _conflict(absolute) from None
            inventories = _inventories() or {}
            if absolute.parent in inventories and absolute.suffix == ".yaml":
                # Only this operation's known mutation can advance membership.
                # Do not adopt concurrently added/removed siblings.
                expected = set(inventories[absolute.parent])
                if os.path.lexists(absolute):
                    expected.add(absolute.name)
                else:
                    expected.discard(absolute.name)
                if not rolling_back and _inventory(absolute.parent) != expected:
                    raise _conflict(absolute.parent)
                inventories[absolute.parent] = frozenset(expected)


def revision_scope_active() -> bool:
    return _active() is not None


def verify_configuration_snapshot() -> None:
    """Refuse a report if any observed input or fragment membership changed."""
    active = _active()
    if active is None:
        raise RuntimeError("Configuration snapshot requires a revision scope")
    for revision in tuple(active.values()):
        verify_revision(revision)
    for directory, names in (_inventories() or {}).items():
        if _inventory(directory) != names:
            raise _conflict(directory)


def capture_configuration_snapshot() -> tuple:
    """Return private immutable revision evidence for an enclosing planner.

    Digests may bind secret-bearing configuration. Never serialize or expose
    this value through a CLI, Web response or public plan fingerprint.
    """
    active = _active()
    if active is None:
        raise RuntimeError("Configuration snapshot requires a revision scope")
    return (
        tuple(sorted(active.items())),
        tuple(sorted((_inventories() or {}).items())),
    )
