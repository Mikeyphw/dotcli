"""Dedicated CLI routing helpers for managed binaries command wiring."""

from __future__ import annotations

import argparse

from rich.console import Console

from dotcli.cli.dispatch import handle_bin_command


def dispatch_bin_command(
    args: argparse.Namespace,
    *,
    console: Console,
    parser_bundle,
    resolve_runtime,
    render_table,
    render_kv_table,
    pick_or_prompt_name,
    run_fzf,
    run_fzf_multi,
    checklist_options,
    guarded,
    open_in_editor,
    default_interpreters,
    binary_rows_fn,
    binary_names_fn,
    show_binary_fn,
    add_binary_fn,
    import_binary_fn,
    edit_binary_targets_fn,
    remove_binary_fn,
    move_binary_fn,
    rename_binary_fn,
    set_binary_enabled_fn,
    set_binaries_enabled_fn=None,
    backup_binary_fn=None,
    restore_binary_fn,
    binary_doctor_fn,
    inventory_rows_fn,
    completion_inventory_fn,
) -> int | None:
    return handle_bin_command(
        args,
        console=console,
        parser=parser_bundle.bin_parser,
        resolve_runtime=resolve_runtime,
        render_table=render_table,
        render_kv_table=render_kv_table,
        pick_or_prompt_name=pick_or_prompt_name,
        run_fzf=run_fzf,
        run_fzf_multi=run_fzf_multi,
        checklist_options=checklist_options,
        guarded=guarded,
        open_in_editor=open_in_editor,
        default_interpreters=default_interpreters,
        binary_rows_fn=binary_rows_fn,
        binary_names_fn=binary_names_fn,
        show_binary_fn=show_binary_fn,
        add_binary_fn=add_binary_fn,
        import_binary_fn=import_binary_fn,
        edit_binary_targets_fn=edit_binary_targets_fn,
        remove_binary_fn=remove_binary_fn,
        move_binary_fn=move_binary_fn,
        rename_binary_fn=rename_binary_fn,
        set_binary_enabled_fn=set_binary_enabled_fn,
        set_binaries_enabled_fn=set_binaries_enabled_fn,
        backup_binary_fn=backup_binary_fn,
        restore_binary_fn=restore_binary_fn,
        binary_doctor_fn=binary_doctor_fn,
        inventory_rows_fn=inventory_rows_fn,
        completion_inventory_fn=completion_inventory_fn,
    )
