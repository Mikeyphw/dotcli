"""Privilege-boundary helpers shared by payload and transport code."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .cancellation import run_cancellable


def shell_quote(value: object) -> str:
    """Return one shell-safe token for use inside ``su -c`` strings."""
    return shlex.quote(str(value))


def shell_join(argv: Iterable[object]) -> str:
    """Render an argv vector as a shell-safe command string."""
    return shlex.join([str(item) for item in argv])


@dataclass(frozen=True)
class RootAdapter:
    """Build and run privileged commands without hard-coding sudo everywhere.

    The adapter has three supported execution modes:
    * already-root: run the command with the requested shell directly;
    * Termux/non-root: prefer ``su -c``;
    * desktop/non-root: use ``sudo sh -c``.
    """

    euid: int | None = None
    prefix: str | None = None
    su_path: str | None = None
    sudo_path: str | None = None

    @property
    def is_root(self) -> bool:
        return (os.geteuid() if self.euid is None else self.euid) == 0

    @property
    def is_termux(self) -> bool:
        value = os.environ.get("PREFIX", "") if self.prefix is None else self.prefix
        return "com.termux" in value

    def argv_for(self, command: str) -> list[str]:
        if self.is_root:
            return ["sh", "-c", command]
        if self.is_termux:
            su = self.su_path if self.su_path is not None else shutil.which("su")
            if not su:
                raise RuntimeError("root access is required but `su` was not found")
            return [su, "-c", command]
        sudo = self.sudo_path if self.sudo_path is not None else shutil.which("sudo")
        if not sudo:
            raise RuntimeError("root access is required but `sudo` was not found")
        return [sudo, "sh", "-c", command]

    def run(
        self, command: str, *, check: bool = True
    ) -> subprocess.CompletedProcess[str]:
        return run_cancellable(self.argv_for(command), text=True, check=check)


def privileged_argv(
    argv: Sequence[object], *, adapter: RootAdapter | None = None
) -> list[str]:
    """Build argv that runs *argv* through the platform root adapter."""
    return (adapter or RootAdapter()).argv_for(shell_join(argv))
