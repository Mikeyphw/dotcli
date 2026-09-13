"""Dedicated CLI routing helpers for completion command wiring."""

from __future__ import annotations

import argparse

from rich.console import Console

from dotcli.cli.dispatch import handle_completion_command


def dispatch_completion_command(
    args: argparse.Namespace,
    *,
    console: Console,
    parser_bundle,
    resolve_runtime,
    managed_completion_rows_fn,
    render_table,
    completion_names_fn,
    pick_or_prompt_name,
    guarded,
    show_completion_fn,
    render_kv_table,
    add_completion_fn,
    open_in_editor,
    edit_completion_targets_fn,
    remove_completion_fn,
    move_completion_fn,
    rename_completion_fn,
    set_completion_enabled_fn,
    set_completions_enabled_fn=None,
    generate_managed_completion_fn=None,
    managed_completion_doctor_fn,
    completion_inventory_fn,
    checklist_options,
    run_fzf_multi,
    run_fzf,
) -> int | None:
    return handle_completion_command(
        args,
        console=console,
        parser=parser_bundle.completion_parser,
        resolve_runtime=resolve_runtime,
        managed_completion_rows_fn=managed_completion_rows_fn,
        render_table=render_table,
        completion_names_fn=completion_names_fn,
        pick_or_prompt_name=pick_or_prompt_name,
        guarded=guarded,
        show_completion_fn=show_completion_fn,
        render_kv_table=render_kv_table,
        add_completion_fn=add_completion_fn,
        open_in_editor=open_in_editor,
        edit_completion_targets_fn=edit_completion_targets_fn,
        remove_completion_fn=remove_completion_fn,
        move_completion_fn=move_completion_fn,
        rename_completion_fn=rename_completion_fn,
        set_completion_enabled_fn=set_completion_enabled_fn,
        set_completions_enabled_fn=set_completions_enabled_fn,
        generate_managed_completion_fn=generate_managed_completion_fn,
        managed_completion_doctor_fn=managed_completion_doctor_fn,
        completion_inventory_fn=completion_inventory_fn,
        checklist_options=checklist_options,
        run_fzf_multi=run_fzf_multi,
        run_fzf=run_fzf,
    )
