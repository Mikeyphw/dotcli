"""Operations screen model for the dotcli TUI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class OperationsScreenModel:
    title: str
    current_host: str
    rsync_available: bool
    git_available: bool
    recent_actions: list[str]

    @classmethod
    def from_state(cls, state: Any) -> "OperationsScreenModel":
        return cls(
            title="Operations",
            current_host=str(getattr(state, "current_host", "") or "unknown"),
            rsync_available=bool(getattr(state, "rsync_available", False)),
            git_available=bool(getattr(state, "git_available", False)),
            recent_actions=[str(item) for item in getattr(state, "recent_actions", [])],
        )
