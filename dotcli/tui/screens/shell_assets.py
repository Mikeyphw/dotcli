"""Shell assets screen model for the dotcli TUI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ShellAssetsScreenModel:
    title: str
    current_host: str
    context: str
    aliases: list[dict[str, str]]
    env: list[dict[str, str]]
    functions: list[dict[str, str]]
    diagnostics: list[str]

    @classmethod
    def from_state(cls, state: Any) -> "ShellAssetsScreenModel":
        return cls(
            title="Shell Assets",
            current_host=str(getattr(state, "current_host", "") or "unknown"),
            context=str(getattr(state, "context", "") or "default"),
            aliases=[dict(row) for row in getattr(state, "aliases", [])],
            env=[dict(row) for row in getattr(state, "env", [])],
            functions=[dict(row) for row in getattr(state, "functions", [])],
            diagnostics=[str(item) for item in getattr(state, "diagnostics", [])],
        )
