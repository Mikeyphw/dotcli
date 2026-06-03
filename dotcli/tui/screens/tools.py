"""Tools screen model for the dotcli TUI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ToolsScreenModel:
    title: str
    current_host: str
    context: str
    rows: list[dict[str, str]]
    diagnostics: list[dict[str, Any]]

    @classmethod
    def from_state(cls, state: Any) -> "ToolsScreenModel":
        return cls(
            title="Tools",
            current_host=str(getattr(state, "current_host", "") or "unknown"),
            context=str(getattr(state, "context", "") or "default"),
            rows=[dict(row) for row in getattr(state, "rows", [])],
            diagnostics=[dict(item) for item in getattr(state, "diagnostics", [])],
        )
