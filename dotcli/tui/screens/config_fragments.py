"""Config fragments screen model for the dotcli TUI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ConfigFragmentsScreenModel:
    title: str
    current_host: str
    common_fragment: str
    host_fragments: list[str]
    count: int

    @classmethod
    def from_state(cls, state: Any) -> "ConfigFragmentsScreenModel":
        host_fragments = list(getattr(state, "host_fragments", []))
        return cls(
            title="Config Fragments",
            current_host=str(getattr(state, "current_host", "") or "unknown"),
            common_fragment=str(getattr(state, "common_fragment", "")),
            host_fragments=host_fragments,
            count=len(host_fragments),
        )
