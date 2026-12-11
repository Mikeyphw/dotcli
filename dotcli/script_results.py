"""Typed result contracts for the script platform."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ScriptResult:
    ok: bool
    changed: bool = False
    dry_run: bool = False
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def success(cls, message="", *, changed=False, dry_run=False, **details):
        return cls(True, changed, dry_run, message, details)

    @classmethod
    def failure(cls, message, **details):
        return cls(False, False, False, message, details)

    @property
    def exit_code(self):
        return 0 if self.ok else 1
