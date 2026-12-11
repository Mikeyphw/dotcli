from __future__ import annotations

from dotcli.runtime_context import runtime_path

"""CLI entrypoint orchestration for parser, dispatch, and top-level command flow."""

from types import ModuleType
from typing import Any

from rich.console import Console

from dotcli.cancellation import cli_cancellation, require_supervision_complete
from dotcli.errors import translate_legacy_error
from dotcli.execution_coordinator import (
    cli_execution_mode,
    coordinated_execution,
    execution_history,
    execution_receipt,
    execution_status,
    inspection_scope,
    reconcile_execution,
    recovery_admission,
    request_execution_cancel,
)
from dotcli.execution_progress import cli_contract_action, local_operation
from dotcli.results import NOT_HANDLED


def dispatch_parsed_args(
    args: Any, *, parser_bundle: Any, console: Console, bindings: ModuleType
) -> int | None:
    command_parsers = {
        "host": parser_bundle.host_parser,
        "symlinks": parser_bundle.symlinks_parser,
        "rsync": parser_bundle.rsync_parser,
        "git": parser_bundle.git_parser,
        "completion": parser_bundle.completion_parser,
        "bin": parser_bundle.bin_parser,
        "tool": parser_bundle.tool_parser,
        "zsh": parser_bundle.zsh_parser,
        "alias": parser_bundle.alias_parser,
        "env": parser_bundle.env_parser,
        "function": parser_bundle.function_parser,
    }

    if args.command == "verify":
        import json

        from dotcli.deployment_verification import verify_deployment
        from dotcli.exit_codes import NOT_FOUND, VALIDATION_ERROR

        result = verify_deployment(args.host, args.context)
        print(json.dumps(result, indent=2), file=console.file)
        if result["status"] == "not_found":
            return NOT_FOUND
        return 0 if result["status"] == "verified" else VALIDATION_ERROR

    if args.command == "reconcile":
        import json

        from dotcli.deployment_reconciliation import reconcile_deployment

        result = reconcile_deployment(
            args.host, args.context, force=args.force, approved=args.yes
        )
        print(json.dumps(result, indent=2), file=console.file)
        return 0

    if args.command in {"plan", "diff"}:
        import json

        from dotcli.deployment_plan import inspect_deployment_plan
        from dotcli.exit_codes import NOT_FOUND, VALIDATION_ERROR

        result = inspect_deployment_plan(
            args.host, args.context, force=args.force, diff=args.command == "diff"
        )
        print(json.dumps(result, indent=2), file=console.file)
        if result["status"] == "not_found":
            return NOT_FOUND
        return 0 if result["status"] == "valid" else VALIDATION_ERROR

    if args.command == "execution":
        import json

        if args.execution_command == "history":
            result = execution_history(limit=args.limit, legacy=args.legacy)
        elif args.execution_command == "status":
            result = execution_status()
        elif args.execution_command == "receipt":
            result = execution_receipt(args.id, legacy=args.legacy)
        elif args.execution_command == "cancel":
            result = request_execution_cancel(args.id)
        else:
            result = reconcile_execution(args.id)
        if not console.file.isatty():
            print(json.dumps(result, indent=2), file=console.file)
        else:
            console.print_json(json.dumps(result))
        return 0

    if args.command == "transaction":
        import json

        from dotcli.asset_transactions import recover_transaction
        from dotcli.transaction_journal import list_transactions

        result = (
            list_transactions()
            if args.transaction_command == "list"
            else recover_transaction(args.id)
        )
        console.print_json(json.dumps(result))
        return 0

    if args.command == "host-info":
        return bindings.handle_host_info_command(
            console=console,
            host_detection_details_fn=bindings.host_detection_details,
            dotfiles_dir=runtime_path("dotfiles", bindings.DOTFILES_DIR),
            hosts_manifest_path_fn=bindings.hosts_file,
            legacy_hosts_paths_fn=bindings.legacy_hosts_files,
            load_yaml_with_legacy_migration_fn=bindings.load_yaml_with_legacy_migration,
        )

    if args.command == "config":
        return bindings.handle_config_command(
            args, console=console, parser=parser_bundle.parser
        )

    if args.command == "host":
        return bindings.handle_host_command(
            args,
            console=console,
            parser=command_parsers["host"],
            get_current_host=bindings.get_host,
            load_dotclirc_manifest=bindings._load_dotclirc_manifest,
            ensure_dotclirc_host_block=bindings._ensure_dotclirc_host_block,
            open_in_editor=bindings._open_in_editor,
            dotfiles_dir=runtime_path("dotfiles", bindings.DOTFILES_DIR),
            hosts_manifest_path=bindings.Path(bindings.hosts_file()),
            legacy_hosts_paths=list(bindings.legacy_hosts_files()),
        )

    if args.command == "generate":
        return bindings.handle_generate_command(
            args, generate_main_fn=bindings.generate_main
        )

    if args.command == "apply":
        return bindings.handle_apply_command(args, apply_main_fn=bindings.apply_main)

    if args.command == "symlinks":
        return bindings.handle_symlinks_command(
            args, console=console, parser=command_parsers["symlinks"]
        )

    if args.command == "env" and args.env_command == "secrets":
        import getpass
        import json
        import os
        import sys

        from dotcli.errors import ValidationError
        from dotcli.shell_assets import secret_storage

        action = args.secret_storage_command
        key = None
        if action == "rotate":
            key = os.environ.get("DOTCLI_NEW_SECRET_KEY")
            if key is None:
                if not sys.stdin.isatty() or not sys.stderr.isatty():
                    raise ValidationError(
                        "DOTCLI_NEW_SECRET_KEY is required for noninteractive rotation."
                    )
                key = getpass.getpass("New secret passphrase: ")
                if key != getpass.getpass("Confirm new secret passphrase: "):
                    raise ValidationError("New passphrase confirmation differs.")
        result = (
            local_operation(secret_storage, action, new_passphrase=key)
            if action in {"migrate", "rotate", "contain"}
            else secret_storage(action, new_passphrase=key)
        )
        print(json.dumps(result, indent=2), file=console.file)
        return 0

    if args.command in {"alias", "env", "function"}:
        return bindings.dispatch_shell_asset_family(
            args,
            console=console,
            parser_bundle=parser_bundle,
            resolve_runtime=bindings._resolve_cli_runtime,
            alias_rows=bindings.alias_rows,
            env_rows=bindings.env_rows,
            function_rows=bindings.function_rows,
            alias_doctor=bindings.alias_doctor,
            env_doctor=bindings.env_doctor,
            function_doctor=bindings.function_doctor,
            alias_inventory=bindings.alias_inventory,
            env_inventory=bindings.env_inventory,
            function_inventory=bindings.function_inventory,
            manifest_path_for_kind=bindings.manifest_path_for_kind,
            shell_asset_names=bindings.shell_asset_names,
            pick_or_prompt_name=bindings._pick_or_prompt_name,
            guarded=bindings._guarded,
            show_shell_asset=bindings.show_shell_asset,
            add_shell_asset=bindings.add_shell_asset,
            open_in_editor=bindings._open_in_editor,
            edit_shell_asset_entry=bindings._edit_shell_asset_entry,
            render_zsh=bindings.render_zsh,
            remove_shell_asset=bindings.remove_shell_asset,
            move_shell_asset=bindings.move_shell_asset,
            rename_shell_asset=bindings.rename_shell_asset,
            set_shell_asset_enabled=bindings.set_shell_asset_enabled,
            checklist_options=bindings._checklist_options,
            run_fzf_multi=bindings.run_fzf_multi,
            run_fzf=bindings.run_fzf,
        )

    if args.command == "completion":
        return bindings.dispatch_completion_command(
            args,
            console=console,
            parser_bundle=parser_bundle,
            resolve_runtime=bindings.resolve_runtime,
            managed_completion_rows_fn=bindings.managed_completion_rows,
            render_table=bindings._render_table,
            completion_names_fn=bindings.completion_names,
            pick_or_prompt_name=bindings._pick_or_prompt_name,
            guarded=bindings._guarded,
            show_completion_fn=bindings.show_completion,
            render_kv_table=bindings._render_kv_table,
            add_completion_fn=bindings.add_completion,
            open_in_editor=bindings._open_in_editor,
            edit_completion_targets_fn=bindings.edit_completion_targets,
            remove_completion_fn=bindings.remove_completion,
            move_completion_fn=bindings.move_completion,
            rename_completion_fn=bindings.rename_completion,
            set_completion_enabled_fn=bindings.set_completion_enabled,
            set_completions_enabled_fn=bindings.set_completions_enabled,
            generate_managed_completion_fn=bindings.generate_managed_completion,
            managed_completion_doctor_fn=bindings.managed_completion_doctor,
            completion_inventory_fn=bindings.completion_inventory,
            checklist_options=bindings._checklist_options,
            run_fzf_multi=bindings.run_fzf_multi,
            run_fzf=bindings.run_fzf,
        )

    if args.command == "tool":
        return bindings.dispatch_tool_command(
            args,
            console=console,
            parser_bundle=parser_bundle,
            resolve_runtime=bindings.resolve_runtime,
            render_table=bindings._render_table,
            tool_rows_fn=bindings.tool_rows,
            pick_or_prompt_name=bindings._pick_or_prompt_name,
            guarded=bindings._guarded,
            tool_show_fn=bindings.tool_show,
            render_kv_table=bindings._render_kv_table,
            add_tool_fn=bindings.add_tool,
            open_in_editor=bindings._open_in_editor,
            tools_file_fn=bindings.tools_file,
            remove_tool_fn=bindings.remove_tool,
            set_tool_enabled_fn=bindings.set_tool_enabled,
            sync_tool_init_fn=bindings.sync_tool_init,
            run_tool_lifecycle_fn=bindings.run_tool_lifecycle,
            tool_doctor_fn=bindings.tool_doctor,
            checklist_options=bindings._checklist_options,
            run_fzf_multi=bindings.run_fzf_multi,
            run_fzf=bindings.run_fzf,
        )

    if args.command == "zsh":
        return bindings.dispatch_zsh_command(
            args,
            console=console,
            parser_bundle=parser_bundle,
            resolve_runtime=bindings._resolve_cli_runtime,
            render_table=bindings._render_table,
            render_kv_table=bindings._render_kv_table,
            guarded=bindings._guarded,
            pick_or_prompt_name=bindings._pick_or_prompt_name,
            run_fzf=bindings.run_fzf,
            run_fzf_multi=bindings.run_fzf_multi,
            checklist_options=bindings._checklist_options,
            open_in_editor=bindings._open_in_editor,
            render_zsh_fn=bindings.render_zsh,
            zsh_doctor_fn=bindings.zsh_doctor,
            source_order_fn=bindings.source_order,
            zsh_files_fn=bindings.zsh_files,
            zsh_missing_fn=bindings.zsh_missing,
            zsh_unused_fn=bindings.zsh_unused,
            zsh_overrides_fn=bindings.zsh_overrides,
            zsh_phases_fn=bindings.zsh_phases,
            zsh_why_fn=bindings.zsh_why,
            startup_trace_fn=bindings.startup_trace,
            source_rows_fn=bindings.source_rows,
            set_source_order_fn=bindings.set_source_order,
            set_source_phase_fn=bindings.set_source_phase,
            move_source_fn=bindings.move_source,
            normalize_sources_fn=bindings.normalize_sources,
            startup_plan_fn=bindings.startup_plan,
            startup_why_fn=bindings.startup_why,
            startup_doctor_fn=bindings.startup_doctor,
            plugin_rows_fn=bindings.plugin_rows,
            resolve_plugins_fn=bindings.resolve_plugins,
            add_plugin_fn=bindings.add_plugin,
            remove_plugin_fn=bindings.remove_plugin,
            move_plugin_fn=bindings.move_plugin,
            set_plugin_enabled_fn=bindings.set_plugin_enabled,
            set_plugin_lazy_fn=bindings.set_plugin_lazy,
            set_plugin_lucid_fn=bindings.set_plugin_lucid,
            set_plugin_phase_fn=bindings.set_plugin_phase,
            set_plugin_order_fn=bindings.set_plugin_order,
            set_plugins_enabled_by_pattern_fn=bindings.set_plugins_enabled_by_pattern,
            remove_plugins_by_pattern_fn=bindings.remove_plugins_by_pattern,
            group_rows_fn=bindings.group_rows,
            group_why_fn=bindings.group_why,
            add_group_fn=bindings.add_group,
            rename_group_fn=bindings.rename_group,
            remove_group_fn=bindings.remove_group,
            set_group_enabled_fn=bindings.set_group_enabled,
            set_group_order_fn=bindings.set_group_order,
            hook_status_fn=bindings.hook_status,
            install_hook_fn=bindings.install_hook,
            remove_hook_fn=bindings.remove_hook,
            zinit_blocks_fn=bindings.zinit_blocks,
            zinit_why_fn=bindings.zinit_why,
            completion_script_fn=bindings.completion_script,
            completion_install_fn=bindings.completion_install,
            completion_candidates_fn=bindings.completion_candidates,
            completion_doctor_fn=bindings.completion_doctor,
            tool_rows_fn=bindings.tool_rows,
            tool_show_fn=bindings.tool_show,
            add_tool_fn=bindings.add_tool,
            remove_tool_fn=bindings.remove_tool,
            set_tool_enabled_fn=bindings.set_tool_enabled,
            sync_tool_init_fn=bindings.sync_tool_init,
            run_tool_lifecycle_fn=bindings.run_tool_lifecycle,
            tool_doctor_fn=bindings.tool_doctor,
            set_mode_fn=bindings.set_mode,
            load_zsh_plugins_manifest_fn=bindings.load_zsh_plugins_manifest,
            load_tools_manifest_fn=bindings.load_tools_manifest,
        )

    if args.command == "prune":
        return bindings.handle_prune_command(
            args, prune_backups_fn=bindings.prune_backups
        )

    if args.command == "bin":
        return bindings.dispatch_bin_command(
            args,
            console=console,
            parser_bundle=parser_bundle,
            resolve_runtime=bindings.resolve_runtime,
            render_table=bindings._render_table,
            render_kv_table=bindings._render_kv_table,
            pick_or_prompt_name=bindings._pick_or_prompt_name,
            run_fzf=bindings.run_fzf,
            run_fzf_multi=bindings.run_fzf_multi,
            checklist_options=bindings._checklist_options,
            guarded=bindings._guarded,
            open_in_editor=bindings._open_in_editor,
            default_interpreters=bindings.DEFAULT_INTERPRETERS,
            binary_rows_fn=bindings.binary_rows,
            binary_names_fn=bindings.binary_names,
            show_binary_fn=bindings.show_binary,
            add_binary_fn=bindings.add_binary,
            import_binary_fn=bindings.import_binary,
            edit_binary_targets_fn=bindings.edit_binary_targets,
            remove_binary_fn=bindings.remove_binary,
            move_binary_fn=bindings.move_binary,
            rename_binary_fn=bindings.rename_binary,
            set_binary_enabled_fn=bindings.set_binary_enabled,
            set_binaries_enabled_fn=bindings.set_binaries_enabled,
            backup_binary_fn=bindings.backup_binary,
            restore_binary_fn=bindings.restore_binary,
            binary_doctor_fn=bindings.binary_doctor,
            inventory_rows_fn=bindings.inventory_rows,
            completion_inventory_fn=bindings.completion_inventory,
        )

    ops_result = bindings.dispatch_ops_command(
        args,
        parser_bundle=parser_bundle,
        run_web_server_fn=bindings.run_web_server,
        rsync_sync_main_fn=bindings.rsync_sync_main,
        rsync_exec_main_fn=bindings.rsync_exec_main,
        git_push_main_fn=bindings.git_push_main,
        git_pull_main_fn=bindings.git_pull_main,
        git_status_main_fn=bindings.git_status_main,
        resolve_conflicts_main_fn=bindings.resolve_conflicts_main,
    )
    if ops_result is not NOT_HANDLED:
        return ops_result

    parser_bundle.parser.print_help()
    return None


def main_impl(*, bindings: ModuleType) -> int | None:
    parser_bundle = bindings.build_parser()
    parser = parser_bundle.parser

    parsed_argv = bindings.normalize_argv()
    if not parsed_argv:
        parser.print_help()
        return 0

    args = parser.parse_args(parsed_argv)

    console = bindings.Console()
    try:
        if args.command == "web":
            return dispatch_parsed_args(
                args, parser_bundle=parser_bundle, console=console, bindings=bindings
            )
        with cli_cancellation():
            mode = cli_execution_mode(args)

            def dispatch():
                result = dispatch_parsed_args(
                    args,
                    parser_bundle=parser_bundle,
                    console=console,
                    bindings=bindings,
                )
                require_supervision_complete()
                return result

            if mode == "recovery":
                with recovery_admission():
                    return dispatch()
            if mode == "live":
                with coordinated_execution(
                    "cli", args.command, contract_action=cli_contract_action(args)
                ) as lease:
                    result = dispatch()
                    lease.exit_code = result or 0
                    if result not in (None, 0):
                        lease.outcome = "error"
                    return result
            with inspection_scope():
                return dispatch()
    except SystemExit:
        raise
    except Exception as exc:
        translated = translate_legacy_error(exc)
        if translated is exc:
            raise
        raise translated from exc
