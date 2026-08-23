"""Dedicated CLI routing helpers for shell-asset command family wiring."""

from __future__ import annotations

import argparse
from pathlib import Path

from rich.console import Console

from dotcli.cli.dispatch import handle_shell_asset_command


def dispatch_shell_asset_family(
    args: argparse.Namespace,
    *,
    console: Console,
    parser_bundle,
    resolve_runtime,
    alias_rows,
    env_rows,
    function_rows,
    alias_doctor,
    env_doctor,
    function_doctor,
    alias_inventory,
    env_inventory,
    function_inventory,
    manifest_path_for_kind,
    shell_asset_names,
    pick_or_prompt_name,
    guarded,
    show_shell_asset,
    add_shell_asset,
    open_in_editor,
    edit_shell_asset_entry,
    render_zsh,
    remove_shell_asset,
    move_shell_asset,
    rename_shell_asset,
    set_shell_asset_enabled,
    checklist_options,
    run_fzf_multi,
    run_fzf,
) -> int | None:
    parser = {
        "alias": parser_bundle.alias_parser,
        "env": parser_bundle.env_parser,
        "function": parser_bundle.function_parser,
    }[args.command]
    row_fn = {"alias": alias_rows, "env": env_rows, "function": function_rows}[
        args.command
    ]
    doctor_fn = {"alias": alias_doctor, "env": env_doctor, "function": function_doctor}[
        args.command
    ]
    inventory_fn = {
        "alias": alias_inventory,
        "env": env_inventory,
        "function": function_inventory,
    }[args.command]
    return handle_shell_asset_command(
        args,
        command_name=args.command,
        console=console,
        parser=parser,
        resolve_runtime=resolve_runtime,
        row_fn=row_fn,
        doctor_fn=doctor_fn,
        inventory_fn=inventory_fn,
        manifest_path_fn=manifest_path_for_kind,
        shell_asset_names_fn=shell_asset_names,
        pick_or_prompt_name=pick_or_prompt_name,
        guarded=guarded,
        show_shell_asset_fn=show_shell_asset,
        add_shell_asset_fn=add_shell_asset,
        open_in_editor=open_in_editor,
        edit_shell_asset_entry_fn=edit_shell_asset_entry,
        render_zsh_fn=render_zsh,
        remove_shell_asset_fn=remove_shell_asset,
        move_shell_asset_fn=move_shell_asset,
        rename_shell_asset_fn=rename_shell_asset,
        set_shell_asset_enabled_fn=set_shell_asset_enabled,
        checklist_options=checklist_options,
        run_fzf_multi=run_fzf_multi,
        run_fzf=run_fzf,
    )
