"""Foundation helpers for safe script execution."""
from __future__ import annotations
import shlex
from dataclasses import dataclass

@dataclass(frozen=True)
class ScriptRequest:
    argv: tuple[str, ...]
    dry_run: bool = False

    @classmethod
    def parse(cls, argv, *, dry_run=False):
        return cls(tuple(str(x) for x in argv), dry_run)

    def shell_preview(self):
        return shlex.join(self.argv)


def run_request(request: ScriptRequest, executor):
    if request.dry_run:
        return executor.preview(request)
    return executor.run(request)
