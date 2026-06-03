"""Diagnostics screen model for the dotcli TUI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DiagnosticsScreenModel:
    title: str
    messages: list[str]
    count: int

    @classmethod
    def from_state(cls, state: Any) -> "DiagnosticsScreenModel":
        messages = [str(item) for item in getattr(state, "messages", [])]
        return cls(title="Diagnostics", messages=messages, count=len(messages))
