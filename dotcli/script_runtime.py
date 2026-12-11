"""Foundation helpers for safe script execution."""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class ScriptRequest:
    argv: tuple[str, ...]
    dry_run: bool = False

    @classmethod
    def parse(cls, argv, *, dry_run=False):
        return cls(tuple(str(x) for x in argv), dry_run)

    @property
    def command_name(self) -> str:
        return self.argv[0] if self.argv else ""

    def shell_preview(self):
        return shlex.join(self.argv)


def run_request(
    request: ScriptRequest,
    executor,
    *,
    capability_preflight: Callable[[ScriptRequest], None] | None = None,
):
    """Run a script request after optional fail-before-mutation preflight."""
    if capability_preflight is not None:
        capability_preflight(request)
    if request.dry_run:
        return executor.preview(request)
    return executor.run(request)
