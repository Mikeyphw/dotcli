"""Repository-owned state and a deliberately shared mutation safety domain."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path

from .runtime_context import RuntimeContext, current_runtime

_NAMESPACE = re.compile(r"v1-[0-9a-f]{64}\Z")


def namespace_key(context: RuntimeContext | None = None) -> str | None:
    """Stable identity from local paths, not host selection or credentials."""
    context = context if context is not None else current_runtime()
    if context is None:
        return None
    identity = [
        str(context.repository),
        str(context.dotfiles),
        str(context.home),
        context.config_filename,
    ]
    payload = json.dumps(identity, ensure_ascii=True, separators=(",", ":"))
    return "v1-" + hashlib.sha256(payload.encode("ascii")).hexdigest()


def valid_namespace(value: object) -> bool:
    return isinstance(value, str) and _NAMESPACE.fullmatch(value) is not None


def scoped_directory(state: Path, namespace: str, area: str, *, create=False) -> Path:
    """Check every owned component, including existing ancestor permissions.

    Read-only callers do not create anything. The state base may be beneath an
    externally managed XDG parent, but none of our owned components is a link.
    """
    from .transaction_journal import _private_directory

    if not valid_namespace(namespace) or area not in {"execution", "web", "builder"}:
        raise ValueError("Invalid state namespace or area")
    directory = Path(state)
    for component in (None, "namespaces", namespace, area):
        if component is not None:
            directory = directory / component
        if create or os.path.lexists(directory):
            _private_directory(directory, create=create)
    return directory


def context_directory(context: RuntimeContext, area: str, *, create=False) -> Path:
    return scoped_directory(context.state, namespace_key(context), area, create=create)


def read_private_state(path: Path, *, limit: int) -> bytes:
    """Bounded read of a private, regular, singly-linked state file."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_nlink != 1
            or stat.S_IMODE(info.st_mode) & 0o077
        ):
            raise PermissionError("Unsafe namespaced state file")
        if info.st_size > limit:
            raise ValueError("Namespaced state file exceeds its storage bound")
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Namespaced state file exceeds its storage bound")
        return data
