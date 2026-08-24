"""Typed operation and dispatch results shared across CLI boundaries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


class _NotHandled:
    __slots__ = ()

    def __repr__(self) -> str:
        return "NOT_HANDLED"


NOT_HANDLED = _NotHandled()


@dataclass(frozen=True)
class OperationResult:
    """Result for operations that may partially succeed across targets."""

    ok: bool
    successes: tuple[str, ...] = ()
    failures: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    summary: str = ""

    @classmethod
    def success(
        cls,
        summary: str = "",
        *,
        successes: Iterable[str] = (),
        warnings: Iterable[str] = (),
    ) -> "OperationResult":
        return cls(
            True,
            tuple(successes),
            (),
            tuple(warnings),
            summary,
        )

    @classmethod
    def failure(
        cls,
        summary: str,
        *,
        successes: Iterable[str] = (),
        failures: Iterable[str] = (),
        warnings: Iterable[str] = (),
    ) -> "OperationResult":
        return cls(
            False,
            tuple(successes),
            tuple(failures),
            tuple(warnings),
            summary,
        )

    @property
    def exit_code(self) -> int:
        return 0 if self.ok else 5


def operation_exit_code(value: object) -> int:
    """Convert a typed or legacy operation result to a process status."""
    if isinstance(value, OperationResult):
        return value.exit_code
    if value is False:
        return 5
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return 0
