"""Thin dotcli executable entrypoint."""

from __future__ import annotations

from dotcli.cli import bindings as _bindings
from dotcli.cli.entrypoint import dispatch_parsed_args as _cli_dispatch_parsed_args
from dotcli.cli.entrypoint import main_impl as _cli_main_impl
from dotcli.cli.runtime import handle_top_level_exception
from dotcli.errors import DotcliError, translate_legacy_error
from dotcli.runtime_context import RuntimeContext, current_runtime, runtime_scope


def _dispatch_parsed_args(args, *, parser_bundle, console):
    return _cli_dispatch_parsed_args(
        args,
        parser_bundle=parser_bundle,
        console=console,
        bindings=_bindings,
    )


def _main_impl():
    return _cli_main_impl(bindings=_bindings)


def main(*, context: RuntimeContext | None = None) -> int | None:
    try:
        with runtime_scope(context or current_runtime() or RuntimeContext.capture()):
            return _main_impl()
    except (KeyboardInterrupt, EOFError, DotcliError) as exc:
        return handle_top_level_exception(exc)
    except Exception as exc:
        translated = translate_legacy_error(exc)
        if translated is exc:
            raise
        return handle_top_level_exception(translated)


if __name__ == "__main__":
    raise SystemExit(main() or 0)
