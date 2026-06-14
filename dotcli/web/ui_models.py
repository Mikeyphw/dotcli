
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

BannerLevel = Literal["info", "success", "warning", "error"]


@dataclass(frozen=True)
class BannerStat:
    label: str
    value: str


@dataclass(frozen=True)
class PageBanner:
    level: BannerLevel
    title: str
    message: str
    details: list[str] = field(default_factory=list)
    stats: list[BannerStat] = field(default_factory=list)
