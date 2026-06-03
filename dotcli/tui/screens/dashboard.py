"""Dashboard screen model for the dotcli TUI scaffold."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DashboardScreenModel:
    title: str
    subtitle: str
    items: list[str]

    @classmethod
    def from_state(cls, state: dict[str, Any]) -> "DashboardScreenModel":
        host = state.get("host", "unknown")
        context = state.get("context", "default")
        return cls(
            title="dotcli",
            subtitle=f"Runtime: {host}:{context}",
            items=list(state.get("screens", [])),
        )
