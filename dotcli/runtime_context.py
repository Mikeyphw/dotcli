"""Immutable, explicitly bound local runtime identity (no process environment writes)."""

from __future__ import annotations

import os
import socket
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from .invariants import validate_config_filename

_KEYS = (
    "DOTCLI_HOST",
    "HOSTNAME",
    "TERMUX_VERSION",
    "DOTCLI_PARENT_HOST",
    "DOTCLI_SHELL_CONTEXT",
    "SUDO_USER",
)


def _absolute(value: str | Path, home: Path) -> Path:
    text = os.fspath(value)
    if text == "~" or text.startswith("~/"):
        text = str(home) + text[1:]
    elif text.startswith("~"):
        raise ValueError(
            "Named-user expansion is not supported in an explicit runtime context"
        )
    return Path(os.path.abspath(text))


@dataclass(frozen=True)
class RuntimeContext:
    repository: Path
    dotfiles: Path
    home: Path
    state: Path
    config_filename: str = "dotclirc.yaml"
    host_inputs: tuple[tuple[str, str], ...] = ()
    hostname: str = ""

    def __post_init__(self):
        for key in ("repository", "dotfiles", "home", "state"):
            value = Path(getattr(self, key))
            if not value.is_absolute() or ".." in value.parts:
                raise ValueError(f"Runtime {key} must be an absolute normalized path")
            object.__setattr__(
                self, key, value.resolve(strict=False) if key != "state" else value
            )
        if self.state.name != "dotcli":
            raise ValueError(
                "Runtime state root must end in dotcli (XDG state convention)"
            )
        validate_config_filename(self.config_filename, "runtime config filename")
        pairs = tuple(tuple(row) for row in self.host_inputs)
        if any(
            len(row) != 2 or row[0] not in _KEYS or not isinstance(row[1], str)
            for row in pairs
        ) or len(dict(pairs)) != len(pairs):
            raise ValueError("Invalid runtime host inputs")
        object.__setattr__(self, "host_inputs", pairs)
        valid_hostname = isinstance(self.hostname, str)
        if not valid_hostname:
            raise ValueError("Invalid runtime hostname")

    @classmethod
    def capture(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        home: Path | None = None,
        package_parent: Path | None = None,
    ) -> RuntimeContext:
        values = dict(os.environ if env is None else env)
        effective_home = Path(home or values.get("HOME") or Path.home()).resolve()
        parent = package_parent or Path(__file__).resolve().parent.parent
        repo = values.get("DOTCLI_REPO_ROOT", "").strip()
        dotfiles = values.get("DOTFILES", "").strip()
        repository = (
            _absolute(repo, effective_home)
            if repo
            else (
                _absolute(dotfiles, effective_home).parent if dotfiles else Path(parent)
            )
        ).resolve()
        managed = (
            _absolute(dotfiles, effective_home) if dotfiles else repository / "dotfiles"
        )
        state = values.get("XDG_STATE_HOME", "").strip()
        return cls(
            repository,
            managed,
            effective_home,
            (
                _absolute(state, effective_home)
                if state
                else effective_home / ".local/state"
            )
            / "dotcli",
            values.get("DOTCLI_CONFIG_FILE", "dotclirc.yaml"),
            tuple((key, values.get(key, "")) for key in _KEYS),
            socket.gethostname(),
        )


_active: ContextVar[RuntimeContext | None] = ContextVar(
    "dotcli_runtime_context", default=None
)


_prompted_secret: ContextVar[str | None] = ContextVar(
    "dotcli_runtime_prompted_secret", default=None
)


def current_runtime() -> RuntimeContext | None:
    return _active.get()


@contextmanager
def runtime_scope(context: RuntimeContext):
    if not isinstance(context, RuntimeContext):
        raise TypeError("Expected RuntimeContext")
    changing = current_runtime() != context
    if changing:
        # A live lease or nested transaction carries authority for its original
        # state root. Never rebind it to another runtime mid-operation.
        from .asset_transactions import _active_transactions
        from .execution_coordinator import current_execution_identifier

        if _active_transactions() or current_execution_identifier() is not None:
            raise ValueError(
                "Cannot change runtime during an active execution or transaction"
            )
    secret_token = _prompted_secret.set(None) if changing else None
    token = _active.set(context)
    try:
        yield context
    finally:
        _active.reset(token)
        if secret_token is not None:
            _prompted_secret.reset(secret_token)


def runtime_path(field: str, fallback):
    context = current_runtime()
    return getattr(context, field) if context is not None else fallback


def runtime_home() -> Path:
    context = current_runtime()
    return context.home if context is not None else Path.home()


def runtime_env(key: str, default=None):
    context = current_runtime()
    if context is None or key not in _KEYS:
        return os.environ.get(key, default)
    return dict(context.host_inputs).get(key, default)


def runtime_child_environment(
    env: Mapping[str, str] | None = None,
) -> dict[str, str] | None:
    """Propagate path and host identity to owned children, never alter os.environ."""
    context = current_runtime()
    if context is None:
        return None if env is None else dict(env)
    result = dict(os.environ if env is None else env)
    result.update(
        HOME=str(context.home),
        DOTCLI_REPO_ROOT=str(context.repository),
        DOTFILES=str(context.dotfiles),
        XDG_STATE_HOME=str(context.state.parent),
        DOTCLI_CONFIG_FILE=context.config_filename,
    )
    inputs = dict(context.host_inputs)
    for key in _KEYS:
        if inputs.get(key):
            result[key] = inputs[key]
        else:
            result.pop(key, None)
    return result


def prompted_secret() -> str:
    """An interactive passphrase is scoped, never embedded in runtime identity."""
    return _prompted_secret.get() or ""


def remember_prompted_secret(value: str) -> None:
    if current_runtime() is None:
        raise RuntimeError("A runtime scope is required to cache a passphrase")
    _prompted_secret.set(value)
