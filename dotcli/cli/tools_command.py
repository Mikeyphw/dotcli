"""Dedicated CLI routing helpers for tool command wiring."""

from __future__ import annotations

import argparse

from rich.console import Console

from dotcli.cli.dispatch import handle_tool_command


def dispatch_tool_command(
    args: argparse.Namespace,
    *,
    console: Console,
    parser_bundle,
    resolve_runtime,
    render_table,
    tool_rows_fn,
    pick_or_prompt_name,
    guarded,
    tool_show_fn,
    render_kv_table,
    add_tool_fn,
    open_in_editor,
    tools_file_fn,
    remove_tool_fn,
    set_tool_enabled_fn,
    sync_tool_init_fn,
    run_tool_lifecycle_fn,
    tool_doctor_fn,
    checklist_options,
    run_fzf_multi,
    run_fzf,
) -> int | None:
    return handle_tool_command(
        args,
        console=console,
        parser=parser_bundle.tool_parser,
        resolve_runtime=resolve_runtime,
        render_table=render_table,
        tool_rows_fn=tool_rows_fn,
        pick_or_prompt_name=pick_or_prompt_name,
        guarded=guarded,
        tool_show_fn=tool_show_fn,
        render_kv_table=render_kv_table,
        add_tool_fn=add_tool_fn,
        open_in_editor=open_in_editor,
        tools_file_fn=tools_file_fn,
        remove_tool_fn=remove_tool_fn,
        set_tool_enabled_fn=set_tool_enabled_fn,
        sync_tool_init_fn=sync_tool_init_fn,
        run_tool_lifecycle_fn=run_tool_lifecycle_fn,
        tool_doctor_fn=tool_doctor_fn,
        checklist_options=checklist_options,
        run_fzf_multi=run_fzf_multi,
        run_fzf=run_fzf,
    )
