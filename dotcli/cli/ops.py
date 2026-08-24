"""Dedicated CLI routing helpers for operation-oriented commands."""

from __future__ import annotations

import argparse

from dotcli.results import NOT_HANDLED
from dotcli.cli.dispatch import (
    handle_git_command,
    handle_rsync_command,
    handle_web_command,
)


def dispatch_ops_command(
    args: argparse.Namespace,
    *,
    parser_bundle,
    run_web_server_fn,
    rsync_sync_main_fn,
    rsync_exec_main_fn,
    git_push_main_fn,
    git_pull_main_fn,
    git_status_main_fn,
    resolve_conflicts_main_fn,
) -> int | None:
    if args.command == "rsync":
        return handle_rsync_command(
            args,
            parser=parser_bundle.rsync_parser,
            rsync_sync_main_fn=rsync_sync_main_fn,
            rsync_exec_main_fn=rsync_exec_main_fn,
        )

    if args.command == "git":
        return handle_git_command(
            args,
            parser=parser_bundle.git_parser,
            git_push_main_fn=git_push_main_fn,
            git_pull_main_fn=git_pull_main_fn,
            git_status_main_fn=git_status_main_fn,
            resolve_conflicts_main_fn=resolve_conflicts_main_fn,
        )

    if args.command == "web":
        return handle_web_command(args, run_web_server_fn=run_web_server_fn)

    return NOT_HANDLED
