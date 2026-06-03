"""Completions screen model for the dotcli TUI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CompletionsScreenModel:
    title: str
    total: int
    enabled: int
    rows: list[dict[str, str]]
    names: list[str]

    @classmethod
    def from_state(cls, state: Any) -> "CompletionsScreenModel":
        return cls(
            title="Completions",
            total=int(getattr(state, "total", 0)),
            enabled=int(getattr(state, "enabled", 0)),
            rows=[dict(row) for row in getattr(state, "rows", [])],
            names=list(getattr(state, "names", [])),
        )
