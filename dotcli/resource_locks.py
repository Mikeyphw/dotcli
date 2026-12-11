"""Durable, cooperative resource arbitration for filesystem transactions.

The short-lived admission flock serializes lease publication; the journal
itself is the durable lease, even after the original process dies.
"""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from pathlib import Path


class ResourceBusyError(BlockingIOError):
    """An overlapping resource belongs to a live or unrecovered transaction."""


@contextmanager
def admission(root: Path):
    from .transaction_journal import _lock, _private_directory, _release_lock, _sync_dir

    _private_directory(root, create=True)
    path = root / "admission.lock"
    try:
        fd = _lock(path, create=True, blocking=True)
    except FileExistsError:
        fd = _lock(path, blocking=True)
    try:
        _sync_dir(root)
        yield
    finally:
        _release_lock(fd)


def resource(path: Path) -> dict:
    from .transaction_journal import journal_root

    path = Path(os.path.abspath(path))
    physical = path.parent.resolve() / path.name
    root = journal_root().resolve()
    namespace_base = root.parent / "namespaces"
    from .state_storage import namespace_key

    # The store itself and all foreign namespaces are protected. Only the
    # active context's builder/web leaves participate in normal transactions.
    if physical == namespace_base or physical in namespace_base.parents:
        raise ValueError("Transaction may not modify the state namespace root")
    if namespace_base in physical.parents:
        parts = physical.relative_to(namespace_base).parts
        if (
            len(parts) < 2
            or parts[0] != namespace_key()
            or parts[1] not in {"builder", "web"}
        ):
            raise ValueError(
                "Transaction may not modify a foreign or protected state namespace"
            )
    for protected in (root, (root.parent / "execution").resolve()):
        if (
            physical == protected
            or physical in protected.parents
            or protected in physical.parents
        ):
            raise ValueError(
                "Transaction may not modify its recovery or execution store"
            )
    try:
        info = path.lstat()
        inode = [info.st_dev, info.st_ino]
    except FileNotFoundError:
        inode = None
    return {"path": str(path), "physical": str(physical), "identity": inode}


def resource_rows(paths) -> list[dict]:
    rows = {}
    for path in paths:
        path = Path(os.path.abspath(path))
        rows[str(path)] = resource(path)
        parent = path.parent
        while parent != parent.parent and not os.path.lexists(parent):
            rows[str(parent)] = resource(parent)
            parent = parent.parent
    return list(rows.values())


def overlap(left: dict, right: dict) -> bool:
    if left["identity"] is not None and left["identity"] == right["identity"]:
        return True
    for a in (Path(left["path"]), Path(left["physical"])):
        for b in (Path(right["path"]), Path(right["physical"])):
            if a == b or a in b.parents or b in a.parents:
                return True
    return False


def recorded_resources(state: dict) -> list[dict]:
    from .transaction_journal import witness_from_record

    rows = list(state.get("resources", []))
    # Preserve compatibility with earlier nonterminal journals. Physical
    # witnesses and original/current inode identities survive process death.
    for name, row in state["entries"].items():
        witness = witness_from_record(row["witness"])
        physical = str(witness.physical_parent / Path(name).name)
        rows.append({"path": name, "physical": physical, "identity": None})
        for allowed in row["allowed"]:
            if allowed["identity"] is not None:
                rows.append(
                    {
                        "path": name,
                        "physical": physical,
                        "identity": allowed["identity"],
                    }
                )
    for name, row in {**state["parents"], **state["staged"]}.items():
        witness = witness_from_record(row["witness"])
        rows.append(
            {
                "path": name,
                "physical": str(witness.physical_parent / Path(name).name),
                "identity": row["identity"],
            }
        )
    for source, backup in state["moves"].items():
        witness = witness_from_record(state["entries"][source]["witness"])
        rows.append(
            {
                "path": backup,
                "physical": str(witness.physical_parent / Path(backup).name),
                "identity": None,
            }
        )
    return rows


def check_reservations(root: Path, owner: str, resources: list[dict]) -> None:
    from .transaction_journal import _ID, _load_state, _private_directory

    for directory in root.iterdir():
        if not _ID.fullmatch(directory.name) or directory.name == owner:
            continue
        try:
            state = _load_state(directory)
        except FileNotFoundError:
            # Before its initial manifest, a journal cannot mutate anything.
            # A missing manifest with backups is corruption, not an orphan.
            _private_directory(directory)
            if all(
                p.name == "lock"
                or re.fullmatch(r"\.journal\.json\.[0-9a-f]{32}\.tmp", p.name)
                for p in directory.iterdir()
            ):
                continue
            raise
        if state["phase"] != "active":
            continue
        held = recorded_resources(state)
        for wanted in resources:
            if any(overlap(wanted, other) for other in held):
                raise ResourceBusyError(
                    f"Resource reserved by transaction {directory.name}: {wanted['path']}"
                )
