#!/usr/bin/env python3
"""Thin dotcli executable entrypoint."""

from __future__ import annotations

from dotcli.cli import bindings as _bindings
from dotcli.cli.entrypoint import dispatch_parsed_args as _cli_dispatch_parsed_args
from dotcli.cli.entrypoint import main_impl as _cli_main_impl
from dotcli.cli.runtime import handle_top_level_exception
from dotcli.errors import DotcliError


def _dispatch_parsed_args(args, *, parser_bundle, console):
    return _cli_dispatch_parsed_args(
        args,
        parser_bundle=parser_bundle,
        console=console,
        bindings=_bindings,
    )


def _main_impl():
    return _cli_main_impl(bindings=_bindings)


def main() -> int | None:
    try:
        return _main_impl()
    except (KeyboardInterrupt, EOFError, DotcliError) as exc:
        return handle_top_level_exception(exc, out=_bindings.console)


if __name__ == "__main__":
    raise SystemExit(main() or 0)
