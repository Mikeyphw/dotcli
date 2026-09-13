from __future__ import annotations

"""CLI bindings for the thin dotcli entrypoint."""

import sys
from pathlib import Path

from rich.console import Console

from dotcli.builder import apply_main, generate_main
from dotcli.host_resolution import get_host, host_detection_details
from dotcli.services.hosts import (
    load_hosts_manifest as service_load_hosts_manifest,
    metadata_from_values as service_host_metadata_from_values,
    plan_host_scaffold as service_plan_host_scaffold,
)
from dotcli.cli.dispatch import (
    handle_apply_command,
    handle_config_command,
    handle_generate_command,
    handle_git_command,
    handle_host_info_command,
    handle_prune_command,
    handle_rsync_command,
    handle_shell_asset_command,
    handle_symlinks_command,
    handle_web_command,
    handle_zsh_command,
)
from dotcli.cli.host_command import handle_host_command
from dotcli.cli.ops import dispatch_ops_command
from dotcli.cli.shell_assets_command import dispatch_shell_asset_family
from dotcli.cli.zsh_command import dispatch_zsh_command
from dotcli.cli.bins_command import dispatch_bin_command
from dotcli.cli.completion_command import dispatch_completion_command
from dotcli.cli.tools_command import dispatch_tool_command
from dotcli.rsync import rsync_sync_main, rsync_exec_main
from dotcli.git import (
    git_push_main,
    git_pull_main,
    git_status_main,
    resolve_conflicts_main,
)
from dotcli.config_io import dump_yaml, load_yaml_with_legacy_migration
from dotcli.dotclirc_manager import (
    dotclirc_dir,
    dotclirc_fragments_exist,
    load_dotclirc,
    remove_dotclirc_host_fragment,
    save_dotclirc,
    save_dotclirc_fragment,
    split_dotclirc,
)
from dotcli.paths import (
    DOTFILES_DIR,
    completions_file,
    config_file,
    legacy_config_files,
    hosts_file,
    legacy_hosts_files,
    tools_file,
)
from dotcli.config_validation import (
    format_config_error,
    validate_dotclirc_config,
    validate_hosts_config,
)
from dotcli.bin_manager import (
    DEFAULT_COMPLETION_KINDS,
    DEFAULT_INTERPRETERS,
    add_binary,
    backup_binary,
    binary_doctor,
    binary_names,
    binary_rows,
    binary_tags,
    edit_binary_targets,
    import_binary,
    inventory_rows,
    move_binary,
    remove_binary,
    rename_binary,
    restore_binary,
    set_binary_enabled,
    set_binaries_enabled,
    show_binary,
)
from dotcli.completion_manager import (
    add_completion,
    completion_doctor as managed_completion_doctor,
    completion_inventory,
    completion_names,
    completion_rows as managed_completion_rows,
    edit_completion_targets,
    generate_completion as generate_managed_completion,
    move_completion,
    remove_completion,
    rename_completion,
    set_completion_enabled,
    set_completions_enabled,
    show_completion,
)
from dotcli.shell_assets import (
    add_shell_asset,
    alias_doctor,
    alias_inventory,
    alias_rows,
    env_doctor,
    env_inventory,
    env_rows,
    function_doctor,
    function_inventory,
    function_rows,
    manifest_path_for_kind,
    migrate_shell_assets,
    move_shell_asset,
    remove_shell_asset,
    rename_shell_asset,
    shell_asset_editor_state,
    set_shell_asset_enabled,
    shell_asset_names,
    shell_asset_tags,
    show_shell_asset,
    update_shell_asset_content,
)
from dotcli.cli.runtime import stdout_console
from dotcli.cli.parser import RichArgumentParser, build_parser, normalize_argv
from dotcli.cli.interaction import (
    checklist_options as _checklist_options,
    console,
    edit_shell_asset_entry as _edit_shell_asset_entry,
    ensure_dotclirc_host_block as _ensure_dotclirc_host_block,
    guarded as _guarded,
    host_metadata_from_args as _host_metadata_from_args,
    load_dotclirc_manifest as _load_dotclirc_manifest,
    open_in_editor as _open_in_editor,
    pick_or_prompt_name as _pick_or_prompt_name,
    print_host_scaffold as _print_host_scaffold,
    prune_backups,
    resolve_cli_runtime as _resolve_cli_runtime,
    run_fzf,
    run_fzf_multi,
    write_host_scaffold as _write_host_scaffold,
    render_kv_table as _render_kv_table,
    render_table as _render_table,
)
from dotcli.web.server import run_web_server
from dotcli.cli.presenters import (
    print_cancelled,
    render_action_result,
    render_issue_list,
    render_shell_asset_details,
    render_shell_asset_doctor,
    render_shell_asset_inventory,
    render_shell_asset_rows,
)
from dotcli.zsh import (
    add_group,
    add_plugin,
    add_tool,
    completion_candidates,
    completion_doctor,
    completion_install,
    completion_script,
    group_why,
    group_rows,
    hook_status,
    install_hook,
    load_zsh_plugins_manifest,
    load_tools_manifest,
    move_plugin,
    move_source,
    plugin_rows,
    remove_plugins_by_pattern,
    remove_group,
    remove_hook,
    remove_plugin,
    remove_tool,
    render_zsh,
    resolve_plugins,
    rename_group,
    set_group_enabled,
    set_group_order,
    set_mode,
    set_plugin_lazy,
    set_plugin_lucid,
    set_plugin_order,
    set_plugin_phase,
    set_plugin_enabled,
    set_plugins_enabled_by_pattern,
    set_source_order,
    set_source_phase,
    set_tool_enabled,
    startup_doctor,
    startup_plan,
    startup_trace,
    startup_why,
    source_order,
    source_rows,
    sync_tool_init,
    tool_doctor,
    tool_rows,
    tool_show,
    resolve_runtime,
    run_tool_lifecycle,
    normalize_sources,
    zsh_unused,
    zinit_blocks,
    zinit_why,
    zsh_doctor,
    zsh_files,
    zsh_missing,
    zsh_overrides,
    zsh_phases,
    zsh_why,
)

# Production mutation bindings use the normalized service boundary.
# Read-only constants and presentation helpers remain imported from managers.
from dotcli.services import binaries as _binary_service
from dotcli.services import completions as _completion_service
from dotcli.services import shell_assets as _shell_asset_service
from dotcli.services import zsh as _zsh_service

backup_binary = _binary_service.backup_binary
restore_binary = _binary_service.restore_binary
show_binary = _binary_service.show_binary
add_binary = _binary_service.add_binary
import_binary = _binary_service.import_binary
remove_binary = _binary_service.remove_binary
rename_binary = _binary_service.rename_binary
move_binary = _binary_service.move_binary
set_binary_enabled = _binary_service.set_binary_enabled
set_binaries_enabled = _binary_service.set_binaries_enabled
edit_binary_targets = _binary_service.edit_binary_targets
binary_doctor = _binary_service.binary_doctor
binary_names = _binary_service.binary_names

show_completion = _completion_service.show_completion
add_completion = _completion_service.add_completion
remove_completion = _completion_service.remove_completion
rename_completion = _completion_service.rename_completion
move_completion = _completion_service.move_completion
set_completion_enabled = _completion_service.set_completion_enabled
set_completions_enabled = _completion_service.set_completions_enabled
edit_completion_targets = _completion_service.edit_completion_targets
managed_completion_doctor = _completion_service.completion_doctor
completion_names = _completion_service.completion_names

add_shell_asset = _shell_asset_service.add_shell_asset
remove_shell_asset = _shell_asset_service.remove_shell_asset
rename_shell_asset = _shell_asset_service.rename_shell_asset
move_shell_asset = _shell_asset_service.move_shell_asset
set_shell_asset_enabled = _shell_asset_service.set_shell_asset_enabled
update_shell_asset_content = _shell_asset_service.update_shell_asset_content

zsh_doctor = _zsh_service.zsh_doctor
startup_doctor = _zsh_service.startup_doctor
tool_doctor = _zsh_service.tool_doctor
tool_rows = _zsh_service.tool_rows
set_plugin_enabled = _zsh_service.set_plugin_enabled
set_tool_enabled = _zsh_service.set_tool_enabled

# Keep the active bindings module addressable for the CLI entrypoint's type expectations.
bindings_module = sys.modules[__name__]


def _print_host_scaffold_result(
    result: dict[str, list[Path]], dry_run: bool = False
) -> None:
    _print_host_scaffold(console, result, dry_run=dry_run)
