"""Zsh screen model for the dotcli TUI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ZshScreenModel:
    title: str
    current_host: str
    context: str
    sources: list[dict[str, str]]
    files: list[str]
    diagnostics: list[str]

    @classmethod
    def from_state(cls, state: Any) -> "ZshScreenModel":
        return cls(
            title="Zsh",
            current_host=str(getattr(state, "current_host", "") or "unknown"),
            context=str(getattr(state, "context", "") or "default"),
            sources=[dict(row) for row in getattr(state, "sources", [])],
            files=[str(item) for item in getattr(state, "files", [])],
            diagnostics=[str(item) for item in getattr(state, "diagnostics", [])],
        )
