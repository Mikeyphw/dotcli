"""CLI runtime helpers for console creation and exception presentation."""

from __future__ import annotations

from rich.console import Console

from dotcli.errors import DotcliError
from dotcli.exit_codes import INTERRUPTED, map_exception_to_exit_code
from dotcli.cli.presenters import (
    create_stderr_console,
    create_stdout_console,
    print_cancelled,
    print_error,
)


def stdout_console(*, theme=None) -> Console:
    return create_stdout_console(theme=theme)


def stderr_console(*, theme=None) -> Console:
    return create_stderr_console(theme=theme)


def handle_top_level_exception(
    error: BaseException, *, out: Console | None = None, err: Console | None = None
) -> int:
    err_console = err or stderr_console()
    out_console = out or stdout_console()
    if isinstance(error, KeyboardInterrupt):
        print_cancelled(err_console, "Cancelled.")
        return INTERRUPTED
    if isinstance(error, EOFError):
        print_cancelled(err_console, "Input cancelled.")
        return INTERRUPTED
    print_error(err_console, error)
    if isinstance(error, DotcliError):
        return map_exception_to_exit_code(error)
    raise error
