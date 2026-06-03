"""Hosts screen model for the dotcli TUI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class HostsScreenModel:
    title: str
    current_host: str
    rows: list[dict[str, str]]
    known_hosts: list[str]
    diagnostics_count: int

    @classmethod
    def from_state(cls, state: Any, *, diagnostics_count: int = 0) -> "HostsScreenModel":
        rows = [dict(row) for row in getattr(state, "rows", [])]
        known_hosts = list(getattr(state, "known_hosts", []))
        current_host = str(getattr(state, "current_host", "") or "unknown")
        return cls(
            title="Hosts",
            current_host=current_host,
            rows=rows,
            known_hosts=known_hosts,
            diagnostics_count=diagnostics_count,
        )
