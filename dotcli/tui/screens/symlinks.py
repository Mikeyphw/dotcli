"""Symlinks screen model for the dotcli TUI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SymlinksScreenModel:
    title: str
    current_host: str
    summary: str
    selected_hosts: list[str]
    total_links: int
    has_plan: bool
    diagnostics_count: int

    @classmethod
    def from_state(cls, state: Any, *, diagnostics_count: int = 0) -> "SymlinksScreenModel":
        selected_hosts = list(getattr(state, "selected_hosts", []))
        total_links = int(getattr(state, "total_links", 0))
        return cls(
            title="Symlinks",
            current_host=str(getattr(state, "current_host", "") or "unknown"),
            summary=str(getattr(state, "summary", "No symlink plan loaded.")),
            selected_hosts=selected_hosts,
            total_links=total_links,
            has_plan=bool(selected_hosts or total_links),
            diagnostics_count=diagnostics_count,
        )
