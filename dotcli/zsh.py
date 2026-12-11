"""
Zsh/Zinit helpers backed by YAML manifests.
"""

from __future__ import annotations

import hashlib
import os
import re
import shlex
import uuid
from copy import deepcopy
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

from rich.console import Console

from dotcli.runtime_context import runtime_env, runtime_home, runtime_path

from .asset_transactions import (
    FilesystemTransaction,
    ensure_transaction_directory,
    transaction_move,
    transaction_roots,
    transaction_unlink,
)
from .bin_manager import (
    DEFAULT_COMPLETION_KINDS,
    DEFAULT_INTERPRETERS,
    binary_names,
    binary_tags,
)
from .builder import _entry_for_host, _infer_order, _infer_phase
from .cancellation import run_cancellable
from .completion_manager import completion_names
from .config_io import (
    atomic_write_text,
    dump_yaml,
    load_validated_yaml_with_legacy_migration,
    load_yaml,
)
from .config_revisions import configuration_exists
from .config_validation import (
    ZSH_PHASES as _ZSH_PHASES,
)
from .config_validation import (
    format_config_error,
    validate_hosts_config,
    validate_tools_config,
    validate_zsh_plugins_config,
)
from .config_validation import (
    validate_dotclirc_config as _validate_dotclirc_config,
)
from .dotclirc_manager import dotclirc_dir as _dotclirc_dir
from .dotclirc_manager import load_dotclirc, save_dotclirc_fragment
from .errors import ManifestValueError
from .host_resolution import get_host
from .invariants import (
    configured_host_names,
    context_key,
    enabled_host_names,
    host_env_key,
    resolve_configured_host,
    validate_context_id,
    validate_host_id,
    validate_name_component,
    validate_plugin_id,
)
from .paths import (
    DOTCLI_DIR as _DOTCLI_DIR,
)
from .paths import (
    DOTFILES_DIR,
    config_file,
    generated_shell_assets_dir,
    generated_shell_dir,
    generated_shell_file,
    hosts_file,
    legacy_config_files,
    legacy_hosts_files,
    repository_root,
    tools_file,
    zsh_plugins_file,
    zshrc_file,
)
from .shell_assets import (
    alias_rows,
    env_rows,
    function_rows,
    render_shell_assets,
    shell_asset_names,
    shell_asset_tags,
)

# Preserve established module-level imports for existing callers.
DOTCLI_DIR = _DOTCLI_DIR
ZSH_PHASES = _ZSH_PHASES
dotclirc_dir = _dotclirc_dir
validate_dotclirc_config = _validate_dotclirc_config


console = Console()

PUBLIC_PHASES = ("pre_init", "init", "post_init", "completion")
INTERNAL_PHASES = ("pre_zinit", "zinit_init", "post_zinit", "post_completion")
PUBLIC_TO_INTERNAL_PHASE = {
    "pre_init": "pre_zinit",
    "init": "zinit_init",
    "post_init": "post_zinit",
    "completion": "post_completion",
}
INTERNAL_TO_PUBLIC_PHASE = {
    value: key for key, value in PUBLIC_TO_INTERNAL_PHASE.items()
}
HOOK_START = "# >>> dotcli zsh >>>"
HOOK_END = "# <<< dotcli zsh <<<"
ADMIN_CONTEXTS = {"termux-root", "sudo", "root-login"}


def _empty_plugin_manifest() -> dict[str, Any]:
    return {"mode": "groups", "default_group": "misc", "groups": {}}


def _default_zinit_manifest_path() -> Path:
    return zsh_plugins_file()


def _managed_hook_body() -> str:
    return "\n".join(
        [
            HOOK_START,
            f'[[ -r "{generated_shell_file("current.zsh")}" ]] && source "{generated_shell_file("current.zsh")}"',
            HOOK_END,
        ]
    )


def load_zsh_plugins_manifest(path: Path | None = None) -> dict[str, Any]:
    manifest_path = path or _default_zinit_manifest_path()
    if not configuration_exists(manifest_path):
        return _empty_plugin_manifest()
    try:
        data = load_yaml(manifest_path)
        validate_zsh_plugins_config(data, manifest_path)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ValueError(format_config_error(exc, manifest_path)) from exc
    if isinstance(data, dict):
        return data
    return dict(data)


def save_zsh_plugins_manifest(data: dict[str, Any], path: Path | None = None) -> None:
    manifest_path = path or _default_zinit_manifest_path()
    validate_zsh_plugins_config(data, manifest_path)
    dump_yaml(manifest_path, data)


def _default_tools_manifest_path() -> Path:
    return tools_file()


def _empty_tools_manifest() -> dict[str, Any]:
    return {
        "tools": {
            "pyenv": {
                "enabled": True,
                "description": "Python version management",
                "phase": "completion",
                "order": 10,
                "detect": {"command": "pyenv"},
                "init": {
                    "mode": "eval",
                    "command": "pyenv",
                    "args": ["init", "-"],
                    "use_smartcache": True,
                },
            },
            "pyenv-virtualenv": {
                "enabled": True,
                "description": "Pyenv virtualenv integration",
                "phase": "completion",
                "order": 20,
                "detect": {"command": "pyenv"},
                "init": {
                    "mode": "eval",
                    "command": "pyenv",
                    "args": ["virtualenv-init", "-"],
                    "use_smartcache": True,
                },
            },
            "rbenv": {
                "enabled": True,
                "description": "Ruby version management",
                "phase": "completion",
                "order": 30,
                "detect": {"command": "rbenv"},
                "init": {
                    "mode": "eval",
                    "command": "rbenv",
                    "args": ["init", "-", "zsh"],
                    "use_smartcache": True,
                },
            },
            "mise": {
                "enabled": True,
                "description": "Polyglot runtime management",
                "phase": "completion",
                "order": 40,
                "detect": {"command": "mise"},
                "init": {
                    "mode": "eval",
                    "command": "mise",
                    "args": ["activate", "zsh"],
                    "use_smartcache": True,
                },
            },
            "atuin": {
                "enabled": True,
                "description": "Shell history sync and search",
                "phase": "completion",
                "order": 50,
                "detect": {"command": "atuin"},
                "init": {
                    "mode": "eval",
                    "command": "atuin",
                    "args": ["init", "zsh"],
                    "use_smartcache": True,
                },
            },
            "oh-my-posh": {
                "enabled": True,
                "description": "Prompt theming",
                "phase": "completion",
                "order": 60,
                "detect": {"command": "oh-my-posh"},
                "init": {
                    "mode": "raw",
                    "raw": 'omp_cfg="$OMP_THEMES_DIR/$OMP_THEME"\nif [[ -f "$omp_cfg" ]]; then\n  smart_eval oh-my-posh init zsh --config "$omp_cfg"\nfi\nunset omp_cfg',
                    "use_smartcache": True,
                },
            },
            "zoxide": {
                "enabled": True,
                "description": "Jump-around directory helper",
                "phase": "post_init",
                "order": 10,
                "contexts": ["user", "chroot:debian"],
                "detect": {"command": "zoxide"},
                "init": {
                    "mode": "eval",
                    "command": "zoxide",
                    "args": ["init", "zsh"],
                    "use_smartcache": True,
                },
            },
            "direnv": {
                "enabled": True,
                "description": "Directory-local environment loading",
                "phase": "post_init",
                "order": 20,
                "contexts": ["user", "chroot:debian", "termux-root"],
                "detect": {"command": "direnv"},
                "init": {
                    "mode": "eval",
                    "command": "direnv",
                    "args": ["hook", "zsh"],
                    "use_smartcache": True,
                },
            },
            "fzf": {
                "enabled": True,
                "description": "fzf runtime styling and shell defaults",
                "phase": "completion",
                "order": 70,
                "detect": {"command": "fzf"},
                "init": {
                    "mode": "export",
                    "exports": {"FZF_DEFAULT_OPTS": """$FZF_DEFAULT_OPTS \\
  --color=fg:#F8F8F2,bg:#161925,hl:#BD93F9 \\
  --color=fg+:#F8F8F2,bg+:#232634,hl+:#8BE9FD \\
  --color=info:#FFB86C,prompt:#FF79C6,spinner:#BD93F9 \\
  --color=pointer:#FF5555,marker:#50FA7B,header:#6272A4 \\
  --color=border:#44475A,gutter:-1 \\
  --height=40% --layout=reverse --border"""},
                },
            },
        }
    }


def load_tools_manifest(path: Path | None = None) -> dict[str, Any]:
    manifest_path = path or _default_tools_manifest_path()
    if not configuration_exists(manifest_path):
        return _empty_tools_manifest()
    try:
        data = load_yaml(manifest_path)
        validate_tools_config(data, manifest_path)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ValueError(format_config_error(exc, manifest_path)) from exc
    return dict(data) if isinstance(data, dict) else {"tools": {}}


def save_tools_manifest(data: dict[str, Any], path: Path | None = None) -> None:
    manifest_path = path or _default_tools_manifest_path()
    validate_tools_config(data, manifest_path)
    dump_yaml(manifest_path, data)


def _host_matches(entry: dict[str, Any], host: str) -> bool:
    return _entry_for_host(entry, host)


def _context_matches(entry: dict[str, Any], context: str) -> bool:
    only_contexts = set(entry.get("contexts", []) or [])
    exclude_contexts = set(entry.get("exclude_contexts", []) or [])
    if only_contexts and context not in only_contexts:
        return False
    return context not in exclude_contexts


def _entry_matches(entry: dict[str, Any], host: str, context: str) -> bool:
    if not bool(entry.get("enabled", True)):
        return False
    if not _context_matches(entry, context):
        return False
    return _host_matches(entry, host)


def _normalize_context_name(value: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-")
    return normalized or "user"


def _fastfetch_enabled_for_context(context: str) -> bool:
    return context not in ADMIN_CONTEXTS and not context.startswith("chroot-root:")


def _fastfetch_init_lines(context: str) -> list[str]:
    if not _fastfetch_enabled_for_context(context):
        return []
    return [
        'if [[ -o interactive && "${TERM_PROGRAM:-}" != "vscode" && "${SHLVL:-1}" -le 1 ]] && command -v fastfetch >/dev/null 2>&1; then',
        "  fastfetch",
        "fi",
    ]


def _parse_context_name(context: str) -> str | None:
    if ":" not in context:
        return None
    _, _, suffix = context.partition(":")
    return suffix or None


def resolve_runtime(
    host: str | None = None, context: str | None = None
) -> dict[str, str]:
    resolved_host = host or runtime_env("DOTCLI_PARENT_HOST") or get_host()
    explicit_context = context or runtime_env("DOTCLI_SHELL_CONTEXT", "").strip()
    if explicit_context:
        resolved_context = explicit_context
    elif os.geteuid() == 0 and runtime_env("TERMUX_VERSION"):
        resolved_context = "termux-root"
    elif os.geteuid() == 0 and runtime_env("SUDO_USER"):
        resolved_context = "sudo"
    elif os.geteuid() == 0:
        resolved_context = "root-login"
    else:
        resolved_context = "user"
    return {
        "host": resolved_host,
        "context": resolved_context,
        "parent_host": runtime_env("DOTCLI_PARENT_HOST", "").strip() or resolved_host,
        "context_name": _parse_context_name(resolved_context) or "",
    }


def _context_filename(context: str) -> str:
    return f"ctx-{context_key(context)}.zsh"


def _context_dispatch_lines(
    default_host: str, output_dir: Path | None = None
) -> list[str]:
    current_host = shlex.quote(default_host)
    runtime_dir = output_dir or generated_shell_dir()
    return [
        "# Generated by dotcli. Do not edit.",
        f'DOTCLI_RUNTIME_HOST="${{DOTCLI_PARENT_HOST:-{current_host}}}"',
        'if [[ -n "${DOTCLI_SHELL_CONTEXT:-}" ]]; then',
        '  DOTCLI_RUNTIME_CONTEXT="$DOTCLI_SHELL_CONTEXT"',
        'elif [[ $EUID -eq 0 && -n "${TERMUX_VERSION:-}" ]]; then',
        '  DOTCLI_RUNTIME_CONTEXT="termux-root"',
        'elif [[ $EUID -eq 0 && -n "${SUDO_USER:-}" ]]; then',
        '  DOTCLI_RUNTIME_CONTEXT="sudo"',
        "elif [[ $EUID -eq 0 ]]; then",
        '  DOTCLI_RUNTIME_CONTEXT="root-login"',
        "else",
        '  DOTCLI_RUNTIME_CONTEXT="user"',
        "fi",
        'DOTCLI_RUNTIME_CONTEXT_KEY="$DOTCLI_RUNTIME_CONTEXT"',
        'DOTCLI_RUNTIME_CONTEXT_KEY="${DOTCLI_RUNTIME_CONTEXT_KEY//-/~2d}"',
        'DOTCLI_RUNTIME_CONTEXT_KEY="${DOTCLI_RUNTIME_CONTEXT_KEY//./~2e}"',
        'DOTCLI_RUNTIME_CONTEXT_KEY="${DOTCLI_RUNTIME_CONTEXT_KEY//:/~3a}"',
        'DOTCLI_RUNTIME_CONTEXT_FILE="ctx-${DOTCLI_RUNTIME_CONTEXT_KEY}.zsh"',
        "export DOTCLI_RUNTIME_HOST DOTCLI_RUNTIME_CONTEXT",
        f'[[ -r "{runtime_dir}/$DOTCLI_RUNTIME_CONTEXT_FILE" ]] && source "{runtime_dir}/$DOTCLI_RUNTIME_CONTEXT_FILE"',
        "",
    ]


def _normalize_public_phase(value: str | None, default: str = "post_init") -> str:
    if value in PUBLIC_PHASES:
        return str(value)
    if value in INTERNAL_TO_PUBLIC_PHASE:
        return INTERNAL_TO_PUBLIC_PHASE[str(value)]
    return default


def _phase_to_internal(value: str | None, default: str = "post_zinit") -> str:
    return PUBLIC_TO_INTERNAL_PHASE.get(
        _normalize_public_phase(
            value, INTERNAL_TO_PUBLIC_PHASE.get(default, "post_init")
        ),
        default,
    )


def _strict_public_phase(value: str, field: str = "phase") -> str:
    if not isinstance(value, str) or value not in PUBLIC_PHASES:
        raise ValueError(f"{field} must be one of: {', '.join(PUBLIC_PHASES)}")
    return value


def _target_home(host: str | None = None) -> Path:
    if host is None or _host_is_local(host):
        return runtime_home()
    hosts = _load_hosts_config()
    resolved = resolve_configured_host(host, hosts)
    if resolved is None:
        return runtime_home()
    entry = hosts.get(resolved, {})
    if isinstance(entry, dict):
        home = entry.get("home")
        if isinstance(home, str) and home.strip():
            return Path(home.strip())
    return runtime_home()


def _expand_detect_path(value: str, host: str | None = None) -> Path:
    if value == "~":
        return _target_home(host)
    if value.startswith("~/"):
        return _target_home(host) / value[2:]
    return Path(value).expanduser()


def _scope_reason(entry: dict[str, Any], host: str, context: str, label: str) -> str:
    if not bool(entry.get("enabled", True)):
        return f"{label} disabled"
    only_contexts = set(entry.get("contexts", []) or [])
    excluded_contexts = set(entry.get("exclude_contexts", []) or [])
    if only_contexts and context not in only_contexts:
        return f"context '{context}' not in {label} contexts"
    if context in excluded_contexts:
        return f"context '{context}' excluded by {label}"
    only_hosts = set(entry.get("only_hosts", []) or [])
    excluded_hosts = set(entry.get("exclude_hosts", []) or [])
    if only_hosts and host not in only_hosts:
        return f"host '{host}' not in {label} only_hosts"
    if host in excluded_hosts:
        return f"host '{host}' excluded by {label}"
    return ""


def _plugin_effective_state(
    plugin: dict[str, Any], host: str, context: str, *, probe_availability: bool = True
) -> dict[str, Any]:
    group_entry = {
        "enabled": plugin.get("group_enabled", True),
        "only_hosts": plugin.get("group_only_hosts", []),
        "exclude_hosts": plugin.get("group_exclude_hosts", []),
        "contexts": plugin.get("group_contexts", []),
        "exclude_contexts": plugin.get("group_exclude_contexts", []),
    }
    group_reason = _scope_reason(group_entry, host, context, "group")
    plugin_reason = _scope_reason(plugin, host, context, "plugin")
    available = (
        _plugin_detected(plugin, host) and _plugin_env_matches(plugin, host)
        if probe_availability
        else None
    )
    reason = group_reason or plugin_reason
    if not reason and available is False:
        reason = "plugin detection failed"
    return {
        "active": not reason,
        "available": available,
        "reason": reason,
    }


def _set_scoped_enabled(
    entry: dict[str, Any],
    *,
    enabled: bool | None,
    toggle: bool,
    host: str | None,
    context: str | None,
) -> None:
    if host and context:
        # Both filters participate; enabling must make both scopes inclusive.
        pass
    if host:
        only = set(entry.get("only_hosts", []) or [])
        excluded = set(entry.get("exclude_hosts", []) or [])
        currently = (not only or host in only) and host not in excluded
        target = (not currently) if toggle else bool(enabled)
        if target:
            excluded.discard(host)
            if only:
                only.add(host)
        else:
            excluded.add(host)
        entry["only_hosts"] = sorted(only)
        entry["exclude_hosts"] = sorted(excluded)
    if context:
        only = set(entry.get("contexts", []) or [])
        excluded = set(entry.get("exclude_contexts", []) or [])
        currently = (not only or context in only) and context not in excluded
        target = (not currently) if toggle else bool(enabled)
        if target:
            excluded.discard(context)
            if only:
                only.add(context)
        else:
            excluded.add(context)
        entry["contexts"] = sorted(only)
        entry["exclude_contexts"] = sorted(excluded)
    if not host and not context:
        current = bool(entry.get("enabled", True))
        entry["enabled"] = (not current) if toggle else bool(enabled)


def _groups(data: dict[str, Any]) -> dict[str, Any]:
    groups = data.setdefault("groups", {})
    if not isinstance(groups, dict):
        raise ManifestValueError("zsh plugin manifest groups must be a mapping")
    return groups


def _manifest_mode(data: dict[str, Any]) -> str:
    mode = data.get("mode")
    return mode if mode in {"groups", "individual"} else "groups"


def _default_group_name(data: dict[str, Any]) -> str:
    default_group = str(data.get("default_group") or "misc").strip()
    return default_group or "misc"


def _zinit_block(plugin: dict[str, Any]) -> dict[str, Any]:
    block = dict(plugin.get("zinit", {}) or {})
    legacy_ice = plugin.get("ice") or []
    if legacy_ice:
        block.setdefault("ice", list(legacy_ice))
    return block


def _plugin_detected(plugin: dict[str, Any], host: str | None = None) -> bool:
    if host is not None and not _host_is_local(host):
        # OV18: remote capability checks are deferred to the target runtime.
        return True
    detect = dict(plugin.get("detect", {}) or {})
    if not detect:
        return True
    command = detect.get("command")
    if isinstance(command, str) and command.strip():
        from shutil import which

        if not which(command.strip()):
            return False
    files = detect.get("files", []) or []
    return not (
        files
        and not any(
            isinstance(file_name, str)
            and file_name.strip()
            and _expand_detect_path(file_name.strip(), host).exists()
            for file_name in files
        )
    )


def _plugin_env_matches(plugin: dict[str, Any], host: str | None = None) -> bool:
    if host is not None and not _host_is_local(host):
        return True
    env = dict((plugin.get("detect", {}) or {}).get("env", {}) or {})
    for env_key, env_value in env.items():
        if not isinstance(env_key, str) or not env_key.strip():
            continue
        if os.environ.get(env_key) != str(env_value):
            return False
    return True


def _ensure_group(
    groups: dict[str, Any],
    group_name: str,
    *,
    phase: str | None = None,
    order: int | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    if group_name not in groups:
        groups[group_name] = {
            "enabled": True,
            "order": 0 if order is None else int(order),
            "phase": _normalize_public_phase(phase, "post_init"),
            "plugins": [],
        }
    group = groups[group_name]
    if phase is not None:
        group["phase"] = _normalize_public_phase(phase, "post_init")
    if order is not None:
        group["order"] = int(order)
    elif "order" not in group:
        group["order"] = 0
    if description is not None:
        group["description"] = description
    group.setdefault("plugins", [])
    return group


def _plugin_sort_key(plugin: dict[str, Any], mode: str) -> tuple[Any, ...]:
    base = (
        INTERNAL_PHASES.index(plugin["phase"]),
        plugin.get("phase_order", 0),
    )
    if mode == "groups":
        return base + (
            plugin.get("group_order", 0),
            plugin.get("order", 0),
            plugin.get("plugin", ""),
        )
    return base + (
        plugin.get("order", 0),
        plugin.get("plugin", ""),
        plugin.get("group", ""),
    )


def _source_item_sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
    phase_index = INTERNAL_PHASES.index(item["phase"])
    if item.get("category") == "plugin":
        return (
            phase_index,
            int(item.get("group_order", 0) or 0),
            int(item.get("order", 0) or 0),
            str(item.get("group", "")),
            str(item.get("target", "")),
        )
    return (
        phase_index,
        -1,
        int(item.get("order", 0) or 0),
        "",
        str(item.get("target", "")),
    )


def resolve_plugins(
    host: str, context: str = "user", path: Path | None = None
) -> list[dict[str, Any]]:
    return _resolve_plugins(load_zsh_plugins_manifest(path), host, context)


def _resolve_plugins(
    manifest: dict[str, Any],
    host: str,
    context: str,
    *,
    probe_availability: bool = True,
) -> list[dict[str, Any]]:
    groups = manifest.get("groups", {}) or {}
    mode = _manifest_mode(manifest)
    resolved: list[dict[str, Any]] = []
    for group_name, group in groups.items():
        if not isinstance(group, dict):
            continue
        group_phase_public = _normalize_public_phase(group.get("phase"), "init")
        group_phase_internal = _phase_to_internal(group_phase_public, "zinit_init")
        group_order = int(group.get("order", 0) or 0)
        for index, plugin in enumerate(group.get("plugins", []) or []):
            if not isinstance(plugin, dict):
                continue
            item = deepcopy(plugin)
            item["group"] = group_name
            item["mode"] = mode
            item["context"] = context
            item["group_phase"] = group_phase_public
            item["group_phase_internal"] = group_phase_internal
            item["phase_public"] = _normalize_public_phase(
                item.get("phase") or group_phase_public, group_phase_public
            )
            item["phase"] = _phase_to_internal(
                item["phase_public"], group_phase_internal
            )
            item["group_order"] = group_order
            item["order"] = int(item.get("order", index) or 0)
            item["phase_order"] = item["order"] if mode == "individual" else group_order
            item["zinit"] = _zinit_block(item)
            item["_index"] = index
            state_probe = dict(item)
            state_probe["group_enabled"] = bool(group.get("enabled", True))
            state_probe["group_only_hosts"] = list(group.get("only_hosts", []) or [])
            state_probe["group_exclude_hosts"] = list(
                group.get("exclude_hosts", []) or []
            )
            state_probe["group_contexts"] = list(group.get("contexts", []) or [])
            state_probe["group_exclude_contexts"] = list(
                group.get("exclude_contexts", []) or []
            )
            state = _plugin_effective_state(
                state_probe, host, context, probe_availability=probe_availability
            )
            item["available"] = state["available"]
            if state["active"]:
                resolved.append(item)
    resolved.sort(key=lambda item: _plugin_sort_key(item, mode))
    return resolved


def _render_plugin_line(plugin: dict[str, Any]) -> list[str]:
    zinit = _zinit_block(plugin)
    source_files = [
        str(value)
        for value in plugin.get("source_files", []) or []
        if isinstance(value, str) and value.strip()
    ]
    explicit_pick = any(
        str(ice).strip().startswith("pick") for ice in zinit.get("ice", []) or []
    )
    if source_files and not explicit_pick:
        zinit = dict(zinit)
        zinit["ice"] = list(zinit.get("ice", []) or [])
        zinit["ice"].insert(0, f'pick"{source_files[0]}"')
    lines: list[str] = []
    if zinit.get("lucid"):
        lines.append("zinit ice lucid")
    if zinit.get("wait") is not None:
        lines.append(f'zinit ice wait"{int(zinit["wait"])}"')
    if zinit.get("blockf"):
        lines.append("zinit ice blockf")
    if zinit.get("compile"):
        lines.append("zinit ice compile")
    if zinit.get("depth") is not None:
        lines.append(f'zinit ice depth="{int(zinit["depth"])}"')
    if zinit.get("atinit"):
        lines.append(f"zinit ice atinit{zinit['atinit']!r}")
    if zinit.get("atload"):
        lines.append(f"zinit ice atload{zinit['atload']!r}")
    for ice in zinit.get("ice", []) or []:
        lines.append(f"zinit ice {ice}")
    source_name = plugin["plugin"]
    source_kind = zinit.get("from")
    if isinstance(source_kind, str) and source_kind:
        lines.append(f"zinit snippet {source_kind}:{source_name}")
    else:
        lines.append(f"zinit light {source_name}")
    if source_files:
        extra_source_files = source_files[1:] if not explicit_pick else source_files
        if extra_source_files:
            repo_dir = source_name.replace("/", "---")
            lines.extend(
                [
                    '_dotcli_plugin_root="${ZINIT[PLUGINS_DIR]:-$HOME/.local/share/zinit/plugins}"',
                    f'_dotcli_plugin_dir="$_dotcli_plugin_root/{repo_dir}"',
                ]
            )
            for relative_path in extra_source_files:
                safe_path = relative_path.replace('"', '\\"')
                lines.append(
                    f'[[ -r "$_dotcli_plugin_dir/{safe_path}" ]] && source "$_dotcli_plugin_dir/{safe_path}"'
                )
            lines.append("unset _dotcli_plugin_dir _dotcli_plugin_root")
    env_detect = dict((plugin.get("detect", {}) or {}).get("env", {}) or {})
    if env_detect:
        tests = []
        for env_key, env_value in env_detect.items():
            if not isinstance(env_key, str) or not env_key.strip():
                continue
            tests.append(f'[[ "${{{env_key}:-}}" == {shlex.quote(str(env_value))} ]]')
        if tests:
            wrapped = [f'if {" && ".join(tests)}; then']
            wrapped.extend(f"  {line}" if line else "" for line in lines)
            wrapped.append("fi")
            return wrapped
    return lines


def _compinit_fingerprint_inputs() -> list[Path]:
    inputs = [
        _default_zinit_manifest_path(),
        _default_tools_manifest_path(),
        runtime_path("dotfiles", DOTFILES_DIR)
        / "common"
        / "sourcing"
        / "90-tool-init.zsh",
    ]
    for completion_dir in (
        runtime_home() / ".completions" / "common",
        runtime_home() / ".completions" / "specific",
    ):
        if completion_dir.exists():
            inputs.append(completion_dir)
            inputs.extend(
                path for path in sorted(completion_dir.rglob("*")) if path.is_file()
            )
    return inputs


def _compinit_fingerprint() -> str:
    digest = hashlib.sha256()
    for path in _compinit_fingerprint_inputs():
        try:
            stat = path.stat()
            payload = f"{path}:{stat.st_mtime_ns}:{stat.st_size}".encode(
                "utf-8", errors="ignore"
            )
        except OSError:
            payload = f"{path}:missing".encode("utf-8", errors="ignore")
        digest.update(payload)
        digest.update(b"\0")
    return digest.hexdigest()


def render_zinit_plugins(
    host: str, context: str = "user", path: Path | None = None, dry_run: bool = False
) -> dict[str, str]:
    grouped = {phase: [] for phase in INTERNAL_PHASES}
    for plugin in resolve_plugins(host, context, path):
        lines = _render_plugin_line(plugin)
        grouped[plugin["phase"]].extend(lines + [""])
    rendered: dict[str, str] = {}
    for phase in INTERNAL_PHASES:
        header = [
            "# Generated by dotcli. Do not edit.",
            f"# zinit plugin phase: {INTERNAL_TO_PUBLIC_PHASE.get(phase, phase)} ({context})",
            "",
        ]
        body = "\n".join(header + grouped[phase]).rstrip() + "\n"
        rendered[phase] = body
    if not dry_run:
        targets = {
            generated_shell_file(f"{phase}.zsh"): body
            for phase, body in rendered.items()
        }
        with FilesystemTransaction(targets) as transaction:
            for out, body in targets.items():
                atomic_write_text(out, body)
            transaction.commit()
    return rendered


def _load_dotclirc() -> dict[str, Any]:
    config_path = config_file()
    try:
        data = load_dotclirc(config_path, legacy_config_files())
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ValueError(format_config_error(exc, config_path)) from exc
    if isinstance(data, dict):
        return data
    return dict(data)


def _load_hosts_config() -> dict[str, Any]:
    hosts_path = hosts_file()
    try:
        data = load_validated_yaml_with_legacy_migration(
            hosts_path, legacy_hosts_files(), validate_hosts_config
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ValueError(format_config_error(exc, hosts_path)) from exc
    if isinstance(data, dict):
        return data
    return dict(data)


def _current_configured_host(hosts: dict[str, Any] | None = None) -> str | None:
    data = hosts if hosts is not None else _load_hosts_config()
    try:
        detected = resolve_configured_host(get_host(), data)
    except ValueError:
        detected = None
    if detected:
        return detected
    enabled = enabled_host_names(data)
    return enabled[0] if enabled else None


def _host_is_local(host: str, hosts: dict[str, Any] | None = None) -> bool:
    data = hosts if hosts is not None else _load_hosts_config()
    resolved = resolve_configured_host(host, data)
    return bool(resolved and resolved == _current_configured_host(data))


def _render_output_dir(host: str, hosts: dict[str, Any] | None = None) -> Path:
    data = hosts if hosts is not None else _load_hosts_config()
    if _host_is_local(host, data):
        return generated_shell_dir()
    return generated_shell_dir() / "hosts" / validate_host_id(host)


def _validate_requested_host(host: str, hosts: dict[str, Any] | None = None) -> str:
    data = hosts if hosts is not None else _load_hosts_config()
    resolved = resolve_configured_host(host, data)
    if resolved is None:
        raise ValueError(f"Unknown host '{host}'")
    return resolved


def _context_runtime_file(output_dir: Path, context: str) -> Path:
    canonical = output_dir / _context_filename(context)
    if canonical.exists():
        return canonical
    legacy = output_dir / f"{_normalize_context_name(context)}.zsh"
    return legacy if legacy.exists() else canonical


def _normalize_host_env_key(host: str) -> str:
    return host_env_key(host)


def _shell_quote(value: str) -> str:
    return shlex.quote(value)


def _host_repo_zshrc_path(host: str) -> Path | None:
    for candidate in (
        runtime_path("dotfiles", DOTFILES_DIR) / host / ".zshrc",
        runtime_path("dotfiles", DOTFILES_DIR) / host / "zshrc.sh",
    ):
        if candidate.exists():
            return candidate
    return None


def _home_target_path(home: str, target: str | None) -> str | None:
    if not target:
        return None
    clean_target = target.lstrip("/")
    if not clean_target:
        return None
    return str(Path(home) / clean_target)


def _common_shell_source(kind: str) -> Path | None:
    mapping = {
        "aliases": runtime_path("dotfiles", DOTFILES_DIR)
        / "common"
        / "sourcing"
        / "aliases.sh",
        "exports": runtime_path("dotfiles", DOTFILES_DIR)
        / "common"
        / "sourcing"
        / "exports.sh",
        "functions": runtime_path("dotfiles", DOTFILES_DIR)
        / "common"
        / "sourcing"
        / "functions.sh",
    }
    path = mapping.get(kind)
    return path if path and path.exists() else None


def _host_shell_source(host: str, kind: str) -> Path | None:
    base = runtime_path("dotfiles", DOTFILES_DIR) / host / "home_sourcing"
    mapping = {
        "aliases": base / "aliases.sh",
        "exports": base / "exports.sh",
        "functions": base / "functions.sh",
        "autostart": base / "autostart.sh",
    }
    path = mapping.get(kind)
    return path if path and path.exists() else None


def _host_file_target(config: dict[str, Any], host: str, rel_path: str) -> str | None:
    host_mapping = ((config.get("hosts", {}) or {}).get(host, {}) or {}).get(
        "files", {}
    ) or {}
    entry = host_mapping.get(rel_path)
    if isinstance(entry, dict):
        target = entry.get("target")
        if isinstance(target, str):
            return target
    return None


def _default_contexts_for_host(
    host: str, hosts_config: dict[str, Any] | None = None
) -> list[str]:
    hosts = hosts_config or _load_hosts_config()
    metadata = hosts.get(host, {}) if isinstance(hosts, dict) else {}
    contexts = ["user", "sudo", "root-login"]
    if host == "termux" or (
        isinstance(metadata, dict) and str(metadata.get("kind", "")) == "termux"
    ):
        contexts.append("termux-root")
    return contexts


def _discover_contexts_from_entries(items: list[dict[str, Any]]) -> set[str]:
    contexts: set[str] = set()
    for item in items:
        for key in ("contexts", "exclude_contexts"):
            for value in item.get(key, []) or []:
                if isinstance(value, str) and value.strip():
                    contexts.add(value.strip())
    return contexts


def _discover_contexts(
    config: dict[str, Any], manifest: dict[str, Any], host: str
) -> list[str]:
    hosts = _load_hosts_config()
    contexts = set(_default_contexts_for_host(host, hosts))
    common_files = (config.get("common", {}) or {}).get(
        "files", (config.get("common", {}) or {})
    )
    host_files = ((config.get("hosts", {}) or {}).get(host, {}) or {}).get(
        "files", {}
    ) or {}
    for entry in list(common_files.values()) + list(host_files.values()):
        if isinstance(entry, dict):
            contexts.update(_discover_contexts_from_entries([entry]))
    for group in (_groups(manifest)).values():
        if not isinstance(group, dict):
            continue
        contexts.update(_discover_contexts_from_entries([group]))
        for plugin in group.get("plugins", []) or []:
            if isinstance(plugin, dict):
                contexts.update(_discover_contexts_from_entries([plugin]))
    for row in [
        *alias_rows(host, "user"),
        *env_rows(host, "user"),
        *function_rows(host, "user"),
    ]:
        contexts.update(_discover_contexts_from_entries([row]))
    tools_manifest = load_tools_manifest()
    for tool in (tools_manifest.get("tools", {}) or {}).values():
        if isinstance(tool, dict):
            contexts.update(_discover_contexts_from_entries([tool]))
    return sorted(contexts or {"user"})


def _render_generated_shell_context(
    host: str, context: str, config: dict[str, Any]
) -> list[str]:
    hosts = _load_hosts_config()
    enabled_hosts = {
        name: metadata
        for name, metadata in hosts.items()
        if isinstance(metadata, dict) and metadata.get("enabled", True)
    }
    current_metadata = enabled_hosts.get(host, {})
    current_home = str(current_metadata.get("home") or runtime_home())
    current_key = _normalize_host_env_key(host)
    repo_root = str(repository_root(require=True))
    dotfiles_root = str(runtime_path("dotfiles", DOTFILES_DIR))
    common_dir = str(runtime_path("dotfiles", DOTFILES_DIR) / "common")
    current_dir = str(runtime_path("dotfiles", DOTFILES_DIR) / host)
    current_repo_zshrc = _host_repo_zshrc_path(host)
    current_bin_target = _host_file_target(config, host, "bin")
    current_completions_target = _host_file_target(config, host, "completions")

    lines = [
        "# Generated shell context. Do not edit.",
        f"export DOTCLI_REPO_ROOT={_shell_quote(repo_root)}",
        f"export DOTCLI_DOTFILES_DIR={_shell_quote(dotfiles_root)}",
        f"export DOTCLI_COMMON_DIR={_shell_quote(common_dir)}",
        f"export DOTCLI_BOOTSTRAP_ZSHRC={_shell_quote(str(zshrc_file()))}",
        f"export DOTCLI_CURRENT_HOST={_shell_quote(host)}",
        f"export DOTCLI_CURRENT_HOST_KEY={_shell_quote(current_key)}",
        f"export DOTCLI_CURRENT_CONTEXT={_shell_quote(context)}",
        f"export DOTCLI_CURRENT_CONTEXT_FILE={_shell_quote(_context_filename(context))}",
        f"export DOTCLI_CURRENT_DIR={_shell_quote(current_dir)}",
        f"export DOTCLI_CURRENT_HOME={_shell_quote(current_home)}",
        f'export DOTCLI_COMMON_ALIASES={_shell_quote(str(_common_shell_source("aliases") or ""))}',
        f'export DOTCLI_COMMON_EXPORTS={_shell_quote(str(_common_shell_source("exports") or ""))}',
        f'export DOTCLI_COMMON_FUNCTIONS={_shell_quote(str(_common_shell_source("functions") or ""))}',
        f'export DOTCLI_CURRENT_ALIASES={_shell_quote(str(_host_shell_source(host, "aliases") or ""))}',
        f'export DOTCLI_CURRENT_EXPORTS={_shell_quote(str(_host_shell_source(host, "exports") or ""))}',
        f'export DOTCLI_CURRENT_FUNCTIONS={_shell_quote(str(_host_shell_source(host, "functions") or ""))}',
        f'export DOTCLI_CURRENT_AUTOSTART={_shell_quote(str(_host_shell_source(host, "autostart") or ""))}',
        f'export DOTCLI_CURRENT_REPO_ZSHRC={_shell_quote(str(current_repo_zshrc or ""))}',
        f'export DOTCLI_CURRENT_BIN={_shell_quote(_home_target_path(current_home, current_bin_target) or "")}',
        f'export DOTCLI_CURRENT_COMPLETIONS={_shell_quote(_home_target_path(current_home, current_completions_target) or "")}',
        "typeset -gA DOTCLI_HOST_KEY_MAP",
        "DOTCLI_HOST_KEY_MAP=(",
    ]
    for host_name in enabled_hosts:
        lines.append(
            f"  {_shell_quote(host_name)} {_shell_quote(_normalize_host_env_key(host_name))}"
        )
    lines.extend(
        [
            ")",
            "",
        ]
    )

    for host_name, metadata in enabled_hosts.items():
        host_key = _normalize_host_env_key(host_name)
        host_home = str(metadata.get("home") or runtime_home())
        host_user = str(metadata.get("user") or "")
        host_ip = str(metadata.get("ip") or "")
        host_port = str(metadata.get("port") or "")
        host_repo_root = str(Path(host_home) / ".local" / "share" / "dotcli")
        host_dotfiles_dir = str(Path(host_repo_root) / "dotfiles")
        host_dir = str(runtime_path("dotfiles", DOTFILES_DIR) / host_name)
        host_repo_zshrc = _host_repo_zshrc_path(host_name)
        host_bin_target = _host_file_target(config, host_name, "bin")
        host_completions_target = _host_file_target(config, host_name, "completions")

        exports = {
            "NAME": host_name,
            "USER": host_user,
            "IP": host_ip,
            "PORT": host_port,
            "HOME": host_home,
            "REPO_ROOT": host_repo_root,
            "DOTFILES_DIR": host_dotfiles_dir,
            "DIR": host_dir,
            "BIN": _home_target_path(host_home, host_bin_target) or "",
            "COMPLETIONS": _home_target_path(host_home, host_completions_target) or "",
            "ALIASES": str(_host_shell_source(host_name, "aliases") or ""),
            "EXPORTS": str(_host_shell_source(host_name, "exports") or ""),
            "FUNCTIONS": str(_host_shell_source(host_name, "functions") or ""),
            "AUTOSTART": str(_host_shell_source(host_name, "autostart") or ""),
            "REPO_ZSHRC": str(host_repo_zshrc or ""),
        }
        for field, value in exports.items():
            lines.append(f"export DOTCLI_HOST_{host_key}_{field}={_shell_quote(value)}")
        lines.append("")

    lines.extend(
        [
            "_dotcli_host_value() {",
            '  local host_name="${1:-}" field="${2:-}"',
            '  [[ -n "$host_name" && -n "$field" ]] || return 1',
            '  local key="${DOTCLI_HOST_KEY_MAP[$host_name]:-}"',
            '  [[ -n "$key" ]] || return 1',
            '  local var_name="DOTCLI_HOST_${key}_${field:u}"',
            '  print -r -- "${(P)var_name:-}"',
            "}",
            "",
            "dotcli_host_ssh_target() {",
            '  local host_name="${1:-}"',
            '  local user="$(_dotcli_host_value "$host_name" USER)"',
            '  local ip="$(_dotcli_host_value "$host_name" IP)"',
            '  [[ -n "$ip" ]] || return 1',
            '  if [[ -n "$user" ]]; then',
            '    print -r -- "${user}@${ip}"',
            "  else",
            '    print -r -- "$ip"',
            "  fi",
            "}",
            "",
            "_dotcli_edit_file() {",
            '  local target="${1:-}"',
            '  [[ -n "${EDITOR:-}" ]] || { print -u2 -- "$EDITOR is not set."; return 1; }',
            '  command -v -- "$EDITOR" >/dev/null 2>&1 || { print -u2 -- "$EDITOR is not executable: $EDITOR"; return 1; }',
            '  [[ -n "$target" && -e "$target" ]] || { print -u2 -- "Managed target not found: ${target:-<empty>}"; return 1; }',
            '  "$EDITOR" "$target"',
            "}",
            "",
            "dtf_edit() {",
            '  local scope="${1:-}" arg2="${2:-}" arg3="${3:-}" target=""',
            '  case "$scope" in',
            "    bootstrap)",
            '      [[ "$arg2" == "zshrc" ]] || { print -u2 -- "Usage: dtf_edit bootstrap zshrc"; return 2; }',
            '      target="$DOTCLI_BOOTSTRAP_ZSHRC"',
            "      ;;",
            "    common)",
            '      case "$arg2" in',
            '        aliases) target="$DOTCLI_COMMON_ALIASES" ;;',
            '        exports) target="$DOTCLI_COMMON_EXPORTS" ;;',
            '        functions) target="$DOTCLI_COMMON_FUNCTIONS" ;;',
            '        *) print -u2 -- "Usage: dtf_edit common aliases|exports|functions"; return 2 ;;',
            "      esac",
            "      ;;",
            "    current)",
            '      case "$arg2" in',
            '        aliases) target="$DOTCLI_CURRENT_ALIASES" ;;',
            '        exports) target="$DOTCLI_CURRENT_EXPORTS" ;;',
            '        functions) target="$DOTCLI_CURRENT_FUNCTIONS" ;;',
            '        autostart) target="$DOTCLI_CURRENT_AUTOSTART" ;;',
            '        repo_zshrc) target="$DOTCLI_CURRENT_REPO_ZSHRC" ;;',
            '        *) print -u2 -- "Usage: dtf_edit current aliases|exports|functions|autostart|repo_zshrc"; return 2 ;;',
            "      esac",
            "      ;;",
            "    host)",
            '      [[ -n "$arg2" && -n "$arg3" ]] || { print -u2 -- "Usage: dtf_edit host <host> aliases|exports|functions|autostart|repo_zshrc"; return 2; }',
            '      case "$arg3" in',
            "        aliases|exports|functions|autostart|repo_zshrc)",
            '          target="$(_dotcli_host_value "$arg2" "$arg3")"',
            "          ;;",
            '        *) print -u2 -- "Usage: dtf_edit host <host> aliases|exports|functions|autostart|repo_zshrc"; return 2 ;;',
            "      esac",
            "      ;;",
            '    *) print -u2 -- "Usage: dtf_edit bootstrap zshrc | common <kind> | current <kind> | host <host> <kind>"; return 2 ;;',
            "  esac",
            '  _dotcli_edit_file "$target"',
            "}",
            "",
            "alias ezsh='dtf_edit current repo_zshrc'",
            "alias ebootstrap='dtf_edit bootstrap zshrc'",
            "alias ealiases='dtf_edit current aliases'",
            "alias eexports='dtf_edit current exports'",
            "alias efunctions='dtf_edit current functions'",
            "alias eautostart='dtf_edit current autostart'",
            "alias ecommon_aliases='dtf_edit common aliases'",
            "alias ecommon_exports='dtf_edit common exports'",
            "alias ecommon_functions='dtf_edit common functions'",
            "",
        ]
    )
    return lines


def _collect_sourceable_entries(
    config: dict[str, Any], host: str, context: str = "user"
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    common_files = (config.get("common", {}) or {}).get(
        "files", (config.get("common", {}) or {})
    )
    host_files = ((config.get("hosts", {}) or {}).get(host, {}) or {}).get(
        "files", {}
    ) or {}
    merged = dict(common_files)
    merged.update(host_files)
    for rel_path, entry in merged.items():
        if not isinstance(entry, dict):
            continue
        if not _entry_matches(entry, host, context):
            continue
        category = entry.get("category")
        if category == "sourcing":
            target = entry.get("target")
            if isinstance(target, str):
                phase = _phase_to_internal(
                    entry.get("phase") or _infer_phase(str(rel_path), category)
                )
                if str(rel_path) == "sourcing/90-tool-init.zsh":
                    continue
                entries.append(
                    {
                        "host": host,
                        "context": context,
                        "logical_name": str(rel_path),
                        "target": target.lstrip("/"),
                        "phase": phase,
                        "phase_public": INTERNAL_TO_PUBLIC_PHASE.get(phase, phase),
                        "category": category,
                        "order": _infer_order(entry, str(rel_path)),
                    }
                )
        elif category == "home_sourcing" and bool(entry.get("sourced")):
            target = entry.get("target")
            if isinstance(target, str):
                phase = _phase_to_internal(
                    entry.get("phase") or _infer_phase(str(rel_path), category)
                )
                target_path = target if target.startswith(".") else f".{target}"
                entries.append(
                    {
                        "host": host,
                        "context": context,
                        "logical_name": target_path,
                        "target": target_path,
                        "phase": phase,
                        "phase_public": INTERNAL_TO_PUBLIC_PHASE.get(phase, phase),
                        "category": category,
                        "order": 100 + _infer_order(entry, str(rel_path)),
                    }
                )
    entries.sort(key=_source_item_sort_key)
    return entries


def _tool_matches(tool: dict[str, Any], host: str, context: str) -> bool:
    return _entry_matches(tool, host, context)


def _tool_detected(tool: dict[str, Any], host: str | None = None) -> bool:
    if host is not None and not _host_is_local(host):
        return True
    detect = dict(tool.get("detect", {}) or {})
    if not detect:
        return True
    command = detect.get("command")
    if isinstance(command, str) and command.strip():
        from shutil import which

        if which(command.strip()):
            return True
    files = detect.get("files", []) or []
    if any(
        isinstance(file_name, str)
        and file_name.strip()
        and _expand_detect_path(file_name.strip(), host).exists()
        for file_name in files
    ):
        return True
    return not bool(command or files)


def resolve_tools(
    host: str, context: str = "user", path: Path | None = None
) -> list[dict[str, Any]]:
    return _resolve_tools(load_tools_manifest(path), host, context)


def _resolve_tools(
    manifest: dict[str, Any],
    host: str,
    context: str,
    *,
    probe_availability: bool = True,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name, entry in (manifest.get("tools", {}) or {}).items():
        if not isinstance(entry, dict):
            continue
        tool = deepcopy(entry)
        tool["name"] = str(name)
        tool["phase"] = _normalize_public_phase(tool.get("phase"), "completion")
        tool["phase_internal"] = _phase_to_internal(tool["phase"], "post_completion")
        tool["order"] = int(tool.get("order", 50) or 50)
        tool["host"] = host
        tool["context"] = context
        available = _tool_detected(tool, host) if probe_availability else None
        reason = _scope_reason(tool, host, context, "tool")
        if not reason and available is False:
            reason = "tool detection failed"
        tool["available"] = available
        tool["active_for_host"] = not reason
        tool["skip_reason"] = reason
        rows.append(tool)
    rows.sort(
        key=lambda item: (
            PUBLIC_PHASES.index(item["phase"]),
            int(item.get("order", 0) or 0),
            item["name"],
        )
    )
    return rows


def _render_tool_init(tool: dict[str, Any]) -> list[str]:
    init = dict(tool.get("init", {}) or {})
    mode = init.get("mode")
    if mode == "raw":
        raw = str(init.get("raw") or "").strip()
        return raw.splitlines() if raw else []
    if mode == "eval":
        command = str(init.get("command") or "").strip()
        args = [str(arg) for arg in init.get("args", []) or []]
        if not command:
            return []
        if init.get("use_smartcache", True):
            joined = " ".join(shlex.quote(part) for part in [command, *args])
            return [f"smart_eval {joined}"]
        joined = " ".join(shlex.quote(part) for part in [command, *args])
        return [f'eval "$({joined})"']
    if mode == "source_file":
        file_name = str(init.get("file") or "").strip()
        return [f'[[ -f "{file_name}" ]] && source "{file_name}"'] if file_name else []
    if mode == "export":
        lines: list[str] = []
        for key, value in dict(init.get("exports", {}) or {}).items():
            lines.append(f"export {key}={_shell_quote(str(value))}")
        return lines
    if mode == "path":
        file_name = str(init.get("file") or "").strip()
        return [f'path_add "{file_name}"'] if file_name else []
    if mode == "function":
        raw = str(init.get("raw") or "").strip()
        return raw.splitlines() if raw else []
    return []


def render_tools_init(
    host: str, context: str = "user", path: Path | None = None
) -> dict[str, str]:
    grouped = {phase: [] for phase in INTERNAL_PHASES}
    for tool in resolve_tools(host, context, path):
        if not tool["active_for_host"]:
            continue
        lines = _render_tool_init(tool)
        if not lines:
            continue
        grouped[tool["phase_internal"]].append(f"# tool: {tool['name']}")
        grouped[tool["phase_internal"]].extend(lines + [""])
    return {
        phase: ("\n".join(grouped[phase]).rstrip() + "\n") if grouped[phase] else ""
        for phase in INTERNAL_PHASES
    }


def sync_tool_init(host: str | None = None, context: str | None = None) -> Path:
    runtime = resolve_runtime(host, context)
    target = (
        runtime_path("dotfiles", DOTFILES_DIR)
        / "common"
        / "sourcing"
        / "90-tool-init.zsh"
    )
    rendered = render_tools_init(runtime["host"], runtime["context"])
    body = "\n".join(
        [
            "# Generated by dotcli tool sync-init. Do not edit manually.",
            "",
            "if (( $+functions[zinit] )); then",
            "  autoload -Uz _zinit",
            "  compdef _zinit zinit",
            "fi",
            "",
            "zstyle ':completion:*' menu select",
            "zstyle ':completion:*' matcher-list 'm:{a-zA-Z}={A-Za-z}'",
            "zstyle ':completion:*' completer _expand _complete _correct _approximate",
            "zstyle ':completion:*' use-cache on",
            "zstyle ':completion:*' cache-path \"${XDG_CACHE_HOME:-$HOME/.cache}/zsh/compcache\"",
            "",
            rendered.get("post_completion", "").rstrip(),
            "",
            "zcomp-doctor() {",
            "  emulate -L zsh",
            '  print -r -- "ZSH_VERSION=$ZSH_VERSION"',
            '  print -r -- "fpath[1..5]=${(j:,:)fpath[1,5]}"',
            '  print -r -- "compinit dump: $ZSH_COMPDUMP"',
            "  command -v compaudit >/dev/null 2>&1 && compaudit | sed -n '1,20p'",
            '  print -r -- "Try: rm -f ${ZSH_CACHE_DIR}/zcompdump-* && exec zsh"',
            "}",
            "",
        ]
    )
    ensure_transaction_directory(target.parent)
    atomic_write_text(target, body, new_mode=0o666)
    return target


def tool_rows(host: str | None = None, context: str = "user") -> list[dict[str, Any]]:
    resolved_host = host or get_host()
    return resolve_tools(resolved_host, context)


def render_zsh(
    host: str,
    dry_run: bool = False,
    context: str | None = None,
    *,
    reconcile: bool = False,
) -> dict[str, str]:
    if dry_run:
        return _render_zsh_impl(host, dry_run=True, context=context)
    with FilesystemTransaction([], collect_nested=True) as transaction:
        outputs = _render_zsh_impl(
            host, dry_run=False, context=context, reconcile=reconcile
        )
        transaction.commit()
    return outputs


def _render_zsh_impl(
    host: str,
    dry_run: bool = False,
    context: str | None = None,
    *,
    compinit_override: str | None = None,
    reconcile: bool = False,
) -> dict[str, str]:
    if compinit_override is not None and not dry_run:
        raise ValueError("A witnessed compinit preview cannot authorize generation")
    hosts = _load_hosts_config()
    host = _validate_requested_host(validate_host_id(host), hosts)
    if context is not None:
        context = validate_context_id(context)
    config = _load_dotclirc()
    manifest = load_zsh_plugins_manifest()
    contexts = [context] if context else _discover_contexts(config, manifest, host)
    filenames = [_context_filename(item) for item in contexts]
    if len(filenames) != len(set(filenames)):
        raise ValueError("context filename collision detected")
    output_dir = _render_output_dir(host, hosts)
    from .generation_preconditions import GenerationPreconditions, builder_render_active

    if reconcile and (dry_run or not builder_render_active()):
        raise ValueError("Reconciliation requires native generation scope")
    if not dry_run and builder_render_active():
        from .shell_assets import SUPPORTED_SCOPES, _generated_asset_file

        stale = [] if reconcile else _stale_render_paths(output_dir, contexts)
        targets = [output_dir / name for name in [*filenames, "current.zsh", "zshrc"]]
        targets.extend(
            _generated_asset_file(host, ctx, scope, kind)
            for ctx in contexts
            for scope in SUPPORTED_SCOPES
            for kind in ("alias", "env", "function")
        )
        targets.extend(stale)
        with GenerationPreconditions(targets, generated=targets).transaction() as tx:
            observations = None
            if reconcile:
                from .deployment_plan import _Observations, _observed_compinit
                from .runtime_context import current_runtime

                observations = _Observations()
                compinit_override = _observed_compinit(current_runtime(), observations)
                observations.verify()
            result = _render_zsh_outputs(
                host,
                config,
                contexts,
                output_dir,
                dry_run,
                compinit_override,
                stale,
                only_changed=reconcile,
            )
            if observations is not None:
                observations.verify()
            tx.commit()
            return result
    return _render_zsh_outputs(
        host, config, contexts, output_dir, dry_run, compinit_override
    )


def _stale_render_paths(output_dir, contexts):
    desired_context_files = {_context_filename(item) for item in contexts}
    stale_paths: list[Path] = []
    if output_dir.exists():
        for stale in output_dir.glob("ctx-*.zsh"):
            if stale.name not in desired_context_files:
                stale_paths.append(stale)
        for legacy in output_dir.glob("*.zsh"):
            if legacy.name in {"current.zsh", *desired_context_files}:
                continue
            if not re.fullmatch(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\.zsh", legacy.name):
                continue
            from .deployment_plan import _observe

            observed = _observe(legacy, "header")
            if (
                observed.kind == "file"
                and (observed.content or b"").rstrip(b"\r\n")
                == b"# Generated by dotcli. Do not edit."
            ):
                stale_paths.append(legacy)
    return stale_paths


def _render_zsh_outputs(
    host,
    config,
    contexts,
    output_dir,
    dry_run,
    compinit_override,
    planned_stale=None,
    *,
    only_changed=False,
):
    outputs: dict[str, str] = {}
    pending_writes: dict[Path, str] = {}

    for runtime_context in contexts:
        compinit_fingerprint = (
            _compinit_fingerprint() if compinit_override is None else compinit_override
        )
        if only_changed:
            render_shell_assets(
                host, runtime_context, write=not dry_run, only_changed=True
            )
        else:
            render_shell_assets(host, runtime_context, write=not dry_run)
        source_entries = _collect_sourceable_entries(config, host, runtime_context)
        tool_rendered = render_tools_init(host, runtime_context)
        shell_context_lines = _render_generated_shell_context(
            host, runtime_context, config
        )
        zinit_rendered = render_zinit_plugins(host, runtime_context, dry_run=True)
        shell_sections: dict[str, list[str]] = {
            phase: [
                "# Generated by dotcli. Do not edit.",
                f"# host: {host}",
                f"# context: {runtime_context}",
                "",
            ]
            for phase in INTERNAL_PHASES
        }
        shell_sections["pre_zinit"].extend(
            [
                "typeset -U path fpath",
                'export PATH="$HOME/.local/bin/common:$HOME/.local/bin/specific:$PATH"',
                "fpath=($HOME/.completions/common $HOME/.completions/specific $fpath)",
                "",
            ]
        )
        shell_sections["pre_zinit"].extend(
            _fastfetch_init_lines(runtime_context) + [""]
        )
        shell_sections["pre_zinit"].extend(shell_context_lines)
        for entry in source_entries:
            shell_sections[entry["phase"]].append(
                f'[ -f "$HOME/{entry["target"]}" ] && source "$HOME/{entry["target"]}"'
            )
        for phase in INTERNAL_PHASES:
            if tool_rendered.get(phase, "").strip():
                shell_sections[phase].append(tool_rendered[phase].rstrip())
        shell_sections["zinit_init"].extend(
            [
                "",
                'ZINIT_HOME="${ZINIT_HOME:-$HOME/.local/share/zinit/zinit.git}"',
                'if [ ! -f "$ZINIT_HOME/zinit.zsh" ] && command -v git >/dev/null 2>&1; then',
                '  mkdir -p "$ZINIT_HOME" 2>/dev/null',
                '  command git clone https://github.com/zdharma-continuum/zinit "$ZINIT_HOME" >/dev/null 2>&1 || true',
                "fi",
                '[ -f "$ZINIT_HOME/zinit.zsh" ] && source "$ZINIT_HOME/zinit.zsh"',
            ]
        )
        for phase in INTERNAL_PHASES:
            if zinit_rendered.get(phase, "").strip():
                shell_sections[phase].append(zinit_rendered[phase].rstrip())
        if runtime_context in {
            "termux-root",
            "sudo",
            "root-login",
        } or runtime_context.startswith("chroot-root:"):
            shell_sections["post_completion"] = shell_sections["post_completion"][:4]
            shell_sections["post_completion"].append(
                "# completions disabled by default for admin/root context"
            )
        else:
            post_completion_entries = shell_sections["post_completion"][4:]
            shell_sections["post_completion"] = shell_sections["post_completion"][:4]
            shell_sections["post_completion"].extend(
                [
                    "setopt COMPLETE_ALIASES",
                    "zmodload zsh/complist 2>/dev/null || true",
                    "autoload -Uz compinit",
                    "autoload -Uz add-zsh-hook",
                    'ZSH_CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/zsh"',
                    'mkdir -p "$ZSH_CACHE_DIR" 2>/dev/null',
                    'ZSH_COMPDUMP="${ZSH_CACHE_DIR}/zcompdump-${ZSH_VERSION}"',
                    f"DOTCLI_ZSH_COMPINIT_FINGERPRINT={shlex.quote(compinit_fingerprint)}",
                    'DOTCLI_ZSH_COMPDUMP_FINGERPRINT_FILE="${ZSH_COMPDUMP}.dotcli-fingerprint"',
                    '_dotcli_zinit_home="${ZINIT_HOME:-$HOME/.local/share/zinit/zinit.git}"',
                    '_dotcli_zinit_root="${_dotcli_zinit_home:h}"',
                    'if [[ -n "$_dotcli_zinit_root" && -d "$_dotcli_zinit_root/completions" ]]; then',
                    '  for _dotcli_broken_completion in "$_dotcli_zinit_root"/completions/_*(N@); do',
                    '    [[ -e "$_dotcli_broken_completion" ]] || rm -f "$_dotcli_broken_completion"',
                    "  done",
                    "fi",
                    'if [[ -z "${DOTCLI_COMPINIT_DONE:-}" ]]; then',
                    "  typeset -g DOTCLI_COMPINIT_DONE=1",
                    "  integer _dotcli_rebuild_compdump=0",
                    '  [[ ! -s "$ZSH_COMPDUMP" ]] && _dotcli_rebuild_compdump=1',
                    '  [[ ! -s "$DOTCLI_ZSH_COMPDUMP_FINGERPRINT_FILE" ]] && _dotcli_rebuild_compdump=1',
                    "  if (( !_dotcli_rebuild_compdump )); then",
                    '    IFS= read -r _dotcli_saved_compinit_fingerprint < "$DOTCLI_ZSH_COMPDUMP_FINGERPRINT_FILE" || _dotcli_saved_compinit_fingerprint=""',
                    '    [[ "$_dotcli_saved_compinit_fingerprint" != "$DOTCLI_ZSH_COMPINIT_FINGERPRINT" ]] && _dotcli_rebuild_compdump=1',
                    "  fi",
                    "  if (( $+functions[zinit] )) && (( $+functions[zicompinit] )); then",
                    "    if (( _dotcli_rebuild_compdump )); then",
                    '      zicompinit -d "$ZSH_COMPDUMP" >/dev/null 2>&1 || zicompinit -i -d "$ZSH_COMPDUMP" >/dev/null 2>&1',
                    '      print -r -- "$DOTCLI_ZSH_COMPINIT_FINGERPRINT" >| "$DOTCLI_ZSH_COMPDUMP_FINGERPRINT_FILE"',
                    '      command zcompile "$ZSH_COMPDUMP" >/dev/null 2>&1 || true',
                    "    else",
                    '      zicompinit -C -d "$ZSH_COMPDUMP" >/dev/null 2>&1 || zicompinit -i -C -d "$ZSH_COMPDUMP" >/dev/null 2>&1',
                    "    fi",
                    "    (( $+functions[zicdreplay] )) && zicdreplay -q",
                    "  else",
                    "    if (( _dotcli_rebuild_compdump )); then",
                    '      compinit -d "$ZSH_COMPDUMP" >/dev/null 2>&1 || compinit -i -d "$ZSH_COMPDUMP" >/dev/null 2>&1',
                    '      print -r -- "$DOTCLI_ZSH_COMPINIT_FINGERPRINT" >| "$DOTCLI_ZSH_COMPDUMP_FINGERPRINT_FILE"',
                    '      command zcompile "$ZSH_COMPDUMP" >/dev/null 2>&1 || true',
                    "    else",
                    '      compinit -C -d "$ZSH_COMPDUMP" >/dev/null 2>&1 || compinit -i -C -d "$ZSH_COMPDUMP" >/dev/null 2>&1',
                    "    fi",
                    "  fi",
                    "  unset _dotcli_rebuild_compdump _dotcli_saved_compinit_fingerprint",
                    "fi",
                    "unset _dotcli_broken_completion _dotcli_zinit_home _dotcli_zinit_root",
                    "",
                ]
            )
            shell_sections["post_completion"].extend(post_completion_entries)
        body = (
            "\n".join(
                line
                for phase in INTERNAL_PHASES
                for line in (shell_sections[phase] + [""])
            ).rstrip()
            + "\n"
        )
        file_name = _context_filename(runtime_context)
        outputs[file_name] = body
        legacy_name = f"{_normalize_context_name(runtime_context)}.zsh"
        outputs.setdefault(legacy_name, body)
        if not dry_run:
            pending_writes[output_dir / file_name] = body

    current_body = "\n".join(_context_dispatch_lines(host, output_dir))
    outputs["current.zsh"] = current_body
    if not dry_run:
        stale_paths = (
            planned_stale
            if planned_stale is not None
            else _stale_render_paths(output_dir, contexts)
        )
        pending_writes[output_dir / "current.zsh"] = current_body
        pending_writes[output_dir / "zshrc"] = current_body
        with FilesystemTransaction(
            transaction_roots([*pending_writes, *stale_paths])
        ) as transaction:
            ensure_transaction_directory(output_dir)
            for stale in stale_paths:
                transaction_unlink(stale, missing_ok=True)
            from .config_io import text_matches

            for target, body_text in pending_writes.items():
                if not only_changed or not text_matches(target, body_text):
                    atomic_write_text(target, body_text)
            transaction.commit()
    return outputs


def source_order(host: str, context: str = "user") -> list[dict[str, Any]]:
    config = _load_dotclirc()
    return _source_order(
        config,
        host,
        context,
        resolve_tools(host, context),
        resolve_plugins(host, context),
    )


def _source_order(
    config: dict[str, Any],
    host: str,
    context: str,
    tools: list[dict[str, Any]],
    plugins: list[dict[str, Any]],
    *,
    probe_availability: bool = True,
) -> list[dict[str, Any]]:
    entries = _collect_sourceable_entries(config, host, context)
    if _fastfetch_enabled_for_context(context):
        entries.append(
            {
                "host": host,
                "logical_name": "fastfetch",
                "target": "fastfetch",
                "phase": "pre_zinit",
                "phase_public": "pre_init",
                "context": context,
                "category": "runtime",
                "order": -10,
                "available": True,
            }
        )
    for tool in tools:
        if not tool.get("active_for_host"):
            continue
        entries.append(
            {
                "host": host,
                "logical_name": tool["name"],
                "target": tool["name"],
                "phase": tool["phase_internal"],
                "phase_public": tool["phase"],
                "context": context,
                "category": "tool",
                "order": tool.get("order", 0),
                "available": tool.get("available", False),
                "enabled": tool.get("enabled", True),
            }
        )
    for plugin in plugins:
        if probe_availability and not _plugin_env_matches(plugin, host):
            continue
        entries.append(
            {
                "plugin": plugin["plugin"],
                "host": host,
                "logical_name": plugin["plugin"],
                "target": plugin["plugin"],
                "phase": plugin["phase"],
                "phase_public": plugin["phase_public"],
                "context": context,
                "category": "plugin",
                "order": plugin.get("order", 0),
                "group": plugin.get("group"),
                "group_order": plugin.get("group_order", 0),
                "zinit": plugin.get("zinit", {}),
            }
        )
    entries.sort(key=_source_item_sort_key)
    return entries


def zsh_files(host: str, context: str = "user") -> list[dict[str, Any]]:
    config = _load_dotclirc()
    entries = _collect_sourceable_entries(config, host, context)
    rows: list[dict[str, Any]] = []
    hosts = _load_hosts_config()
    resolved_host = _validate_requested_host(host, hosts)
    metadata = hosts.get(resolved_host, {}) if isinstance(hosts, dict) else {}
    target_home = Path(str((metadata or {}).get("home") or runtime_home()))
    local_runtime = _host_is_local(resolved_host, hosts)
    for entry in entries:
        target = str(target_home / entry["target"])
        rows.append(
            {
                "phase": entry["phase_public"],
                "category": entry["category"],
                "logical_name": entry["logical_name"],
                "context": context,
                "target": target,
                "exists": Path(target).exists() if local_runtime else None,
            }
        )
    for tool in resolve_tools(host, context):
        rows.append(
            {
                "phase": tool["phase"],
                "category": "tool",
                "logical_name": tool["name"],
                "context": context,
                "target": "generated:tool-init",
                "exists": True,
            }
        )
    has_alias_assets = bool(alias_rows())
    has_env_assets = bool(env_rows())
    has_function_assets = bool(function_rows())
    for scope in ("common", "pc-common", "host"):
        for kind, label, should_include in (
            ("alias", "shell-asset", has_alias_assets),
            ("env", "shell-asset", has_env_assets),
            ("function", "shell-asset", has_function_assets),
        ):
            if not should_include:
                continue
            path = (
                generated_shell_assets_dir()
                / validate_host_id(host)
                / validate_context_id(context)
                / f"{scope}-{'aliases' if kind == 'alias' else 'exports' if kind == 'env' else 'functions'}.sh"
            )
            rows.append(
                {
                    "phase": "pre_init" if kind == "env" else "post_init",
                    "category": label,
                    "logical_name": f"{scope}-{kind}",
                    "context": context,
                    "target": str(path),
                    "exists": path.exists(),
                }
            )
    return rows


def zsh_missing(host: str, context: str = "user") -> list[dict[str, Any]]:
    return [row for row in zsh_files(host, context) if row["exists"] is False]


def zsh_phases(host: str, context: str = "user") -> list[dict[str, Any]]:
    counts: dict[str, dict[str, int]] = {
        phase: {"files": 0, "plugins": 0} for phase in INTERNAL_PHASES
    }
    for item in source_order(host, context):
        phase = item["phase"]
        category = item.get("category")
        if category == "plugin":
            counts[phase]["plugins"] += 1
        else:
            counts[phase]["files"] += 1
    return [
        {
            "phase": INTERNAL_TO_PUBLIC_PHASE.get(phase, phase),
            "files": counts[phase]["files"],
            "plugins": counts[phase]["plugins"],
            "total": counts[phase]["files"] + counts[phase]["plugins"],
        }
        for phase in INTERNAL_PHASES
    ]


def zsh_overrides(host: str, context: str = "user") -> list[dict[str, str]]:
    config = _load_dotclirc()
    common = (config.get("common", {}) or {}).get(
        "files", (config.get("common", {}) or {})
    )
    host_files = ((config.get("hosts", {}) or {}).get(host, {}) or {}).get(
        "files", {}
    ) or {}
    rows: list[dict[str, str]] = []
    for rel_path, host_entry in host_files.items():
        common_entry = common.get(rel_path)
        if common_entry is None:
            continue
        common_target = (
            common_entry.get("target")
            if isinstance(common_entry, dict)
            else str(common_entry)
        )
        host_target = (
            host_entry.get("target")
            if isinstance(host_entry, dict)
            else str(host_entry)
        )
        if str(common_target) != str(host_target):
            rows.append(
                {
                    "logical_name": str(rel_path),
                    "common_target": str(common_target),
                    "host_target": str(host_target),
                }
            )
    return rows


def zsh_why(host: str, context: str, needle: str | None = None) -> dict[str, Any]:
    if needle is None:
        needle = context
        context = "user"
    query = needle.strip()
    if not query:
        raise ValueError("why requires a file, target, or plugin name")
    for item in source_order(host, context):
        if (
            query
            in {
                str(item.get("logical_name", "")),
                str(item.get("target", "")),
                str(item.get("plugin", "")),
            }
            or query == str(item.get("logical_name", "")).split("/")[-1]
        ):
            result = dict(item)
            result["phase"] = result.get("phase_public", result.get("phase"))
            if item.get("category") == "plugin":
                result.update(zinit_why(host, context, str(item["logical_name"])))
            elif item.get("category") == "tool":
                result.update(tool_show(str(item["logical_name"]), host, context))
            return result
    raise ValueError(f"No zsh or zinit item matched '{query}'")


def zinit_blocks(host: str, context: str = "user") -> list[dict[str, str]]:
    rendered = render_zinit_plugins(host, context, dry_run=True)
    rows: list[dict[str, str]] = []
    for phase in INTERNAL_PHASES:
        rows.append(
            {
                "phase": INTERNAL_TO_PUBLIC_PHASE.get(phase, phase),
                "content": rendered.get(phase, ""),
            }
        )
    return rows


def _all_plugins_raw() -> list[dict[str, Any]]:
    data = load_zsh_plugins_manifest()
    rows: list[dict[str, Any]] = []
    for group_name, group in (_groups(data)).items():
        if not isinstance(group, dict):
            continue
        group_phase = _normalize_public_phase(group.get("phase"), "init")
        group_order = int(group.get("order", 0) or 0)
        for index, plugin in enumerate(group.get("plugins", []) or []):
            if not isinstance(plugin, dict):
                continue
            row = deepcopy(plugin)
            row["group"] = group_name
            row["group_enabled"] = bool(group.get("enabled", True))
            row["group_only_hosts"] = list(group.get("only_hosts", []) or [])
            row["group_exclude_hosts"] = list(group.get("exclude_hosts", []) or [])
            row["group_contexts"] = list(group.get("contexts", []) or [])
            row["group_exclude_contexts"] = list(
                group.get("exclude_contexts", []) or []
            )
            row["group_phase"] = group_phase
            row["group_order"] = group_order
            row["_index"] = index
            row["phase"] = _normalize_public_phase(
                plugin.get("phase") or group_phase, group_phase
            )
            row["order"] = int(plugin.get("order", index) or 0)
            row["zinit"] = _zinit_block(row)
            rows.append(row)
    return rows


def _plugin_group_matches(plugin: dict[str, Any], host: str, context: str) -> bool:
    group_entry = {
        "enabled": plugin.get("group_enabled", True),
        "only_hosts": plugin.get("group_only_hosts", []),
        "exclude_hosts": plugin.get("group_exclude_hosts", []),
        "contexts": plugin.get("group_contexts", []),
        "exclude_contexts": plugin.get("group_exclude_contexts", []),
    }
    return _entry_matches(group_entry, host, context)


def _plugin_name_matches_pattern(name: str, pattern: str) -> bool:
    short = name.split("/")[-1]
    return fnmatch(name, pattern) or fnmatch(short, pattern)


def _rendered_zinit_command(plugin: dict[str, Any]) -> str:
    return " ; ".join(_render_plugin_line(plugin))


def zinit_why(
    host: str, context: str, plugin_name: str | None = None
) -> dict[str, Any]:
    if plugin_name is None:
        plugin_name = context
        context = "user"
    query = plugin_name.strip()
    if not query:
        raise ValueError("zinit why requires a plugin name")
    for plugin in _all_plugins_raw():
        name = str(plugin.get("plugin", ""))
        if query == name or query == name.split("/")[-1]:
            state = _plugin_effective_state(plugin, host, context)
            return {
                "plugin": name,
                "group": plugin["group"],
                "host": host,
                "context": context,
                "phase": plugin["phase"],
                "order": plugin["order"],
                "group_order": plugin["group_order"],
                "enabled": bool(plugin.get("enabled", True)),
                "active_for_host": state["active"],
                "available": state["available"],
                "group_enabled": bool(plugin.get("group_enabled", True)),
                "group_contexts": list(plugin.get("group_contexts", []) or []),
                "group_exclude_contexts": list(
                    plugin.get("group_exclude_contexts", []) or []
                ),
                "exclude_hosts": list(plugin.get("exclude_hosts", []) or []),
                "only_hosts": list(plugin.get("only_hosts", []) or []),
                "contexts": list(plugin.get("contexts", []) or []),
                "exclude_contexts": list(plugin.get("exclude_contexts", []) or []),
                "zinit": plugin.get("zinit", {}),
                "rendered": _rendered_zinit_command(plugin),
                "skip_reason": state["reason"],
            }
    raise ValueError(f"Plugin '{plugin_name}' not found")


def startup_plan(host: str, context: str = "user") -> list[dict[str, Any]]:
    return source_order(host, context)


def startup_trace(host: str, context: str = "user") -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, item in enumerate(source_order(host, context), start=1):
        row = dict(item)
        row["index"] = index
        row["phase"] = row.get("phase_public", row.get("phase"))
        rows.append(row)
    return rows


def zsh_unused(host: str, context: str = "user") -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for group in group_rows(host, context):
        if group["active_for_host"]:
            continue
        entry = {
            "enabled": group.get("enabled", True),
            "contexts": group.get("contexts", []),
            "exclude_contexts": group.get("exclude_contexts", []),
            "only_hosts": group.get("only_hosts", []),
            "exclude_hosts": group.get("exclude_hosts", []),
        }
        rows.append(
            {
                "kind": "group",
                "name": group["group"],
                "phase": group["phase"],
                "group": group["group"],
                "reason": _scope_reason(entry, host, context, "group"),
            }
        )
    for plugin in plugin_rows(host, context):
        if plugin["active_for_host"]:
            continue
        rows.append(
            {
                "kind": "plugin",
                "name": str(plugin["plugin"]),
                "phase": plugin["phase"],
                "group": plugin["group"],
                "reason": plugin.get("skip_reason") or "plugin inactive",
            }
        )
    for tool in tool_rows(host, context):
        if tool["active_for_host"]:
            continue
        rows.append(
            {
                "kind": "tool",
                "name": tool["name"],
                "phase": tool["phase"],
                "group": "",
                "reason": tool.get("skip_reason") or "tool inactive",
            }
        )
    rows.sort(
        key=lambda item: (item["kind"], item["phase"], item["group"], item["name"])
    )
    return rows


def startup_why(host: str, context: str, needle: str) -> dict[str, Any]:
    return zsh_why(host, context, needle)


def _rendered_current_host() -> str | None:
    current = generated_shell_file("current.zsh")
    if not current.exists():
        return None
    content = current.read_text(encoding="utf-8")
    match = re.search(r'DOTCLI_RUNTIME_HOST="\$\{DOTCLI_PARENT_HOST:-(.+?)\}"', content)
    if not match:
        return None
    return match.group(1)


def startup_doctor(host: str, context: str = "user") -> list[str]:
    issues: list[str] = []
    manifest = load_zsh_plugins_manifest()
    groups = _groups(manifest)
    seen: set[str] = set()
    for item in source_order(host, context):
        if item.get("category") == "plugin":
            key = "::".join(
                [
                    str(item["phase"]),
                    str(item.get("group", "")),
                    str(item["logical_name"]),
                    str(item.get("order", "")),
                    _rendered_zinit_command(item),
                ]
            )
        elif item.get("category") == "tool":
            key = "::".join(
                [
                    str(item["phase"]),
                    "tool",
                    str(item["logical_name"]),
                    str(item.get("order", "")),
                ]
            )
        else:
            key = f"{item['phase']}::{item['logical_name']}"
        if key in seen:
            issues.append(
                f"duplicate load item: {item['logical_name']} in {item.get('phase_public', item['phase'])}"
            )
        seen.add(key)
    if not groups:
        issues.append("no zinit groups configured in zsh_plugins.yaml")
    for tool in tool_rows(host, context):
        if tool.get("phase") not in PUBLIC_PHASES:
            issues.append(f"tool {tool['name']} has invalid phase {tool.get('phase')}")
        if tool.get("contexts") and tool.get("exclude_contexts"):
            overlap = sorted(
                set(tool.get("contexts", [])) & set(tool.get("exclude_contexts", []))
            )
            if overlap:
                issues.append(
                    f"tool {tool['name']} has impossible context filters: {', '.join(overlap)}"
                )
        init = dict(tool.get("init", {}) or {})
        if init.get("mode") == "eval" and not init.get("use_smartcache", True):
            issues.append(
                f"tool {tool['name']} eval init does not use smart_eval/smartcache"
            )
    duplicate_counts: dict[str, int] = {}
    for row in _all_plugins_raw():
        plugin_key = str(row.get("plugin"))
        duplicate_counts[plugin_key] = duplicate_counts.get(plugin_key, 0) + 1
        if row.get("phase") not in PUBLIC_PHASES:
            issues.append(
                f"plugin {row['plugin']} has invalid phase {row.get('phase')}"
            )
        if row.get("contexts") and row.get("exclude_contexts"):
            overlap = sorted(
                set(row.get("contexts", [])) & set(row.get("exclude_contexts", []))
            )
            if overlap:
                issues.append(
                    f"plugin {row['plugin']} has impossible context filters: {', '.join(overlap)}"
                )
        if row.get("only_hosts") and row.get("exclude_hosts"):
            overlap = sorted(
                set(row.get("only_hosts", [])) & set(row.get("exclude_hosts", []))
            )
            if overlap:
                issues.append(
                    f"plugin {row['plugin']} has impossible host filters: {', '.join(overlap)}"
                )
    for plugin_name, count in duplicate_counts.items():
        if count > 1:
            issues.append(f"plugin {plugin_name} is defined {count} times")
    hosts = _load_hosts_config()
    resolved_host = resolve_configured_host(host, hosts)
    if resolved_host is None:
        issues.append(f"unknown host: {host}")
        local_runtime = True
        output_dir = generated_shell_dir()
    else:
        host = resolved_host
        local_runtime = _host_is_local(host, hosts)
        output_dir = _render_output_dir(host, hosts)
    if local_runtime:
        hook = hook_status()
        if hook["status"] == "missing":
            issues.append("dotcli zsh hook is not installed in ~/.zshrc")
        elif hook["status"] == "stale":
            issues.append(
                "dotcli zsh hook exists but does not point at the current generated zshrc"
            )
    generated = output_dir / "current.zsh"
    if not generated.exists():
        issues.append("generated current.zsh is missing; run `dotcli zsh render`")
    if local_runtime:
        rendered_host = _rendered_current_host()
        if rendered_host and rendered_host != host:
            issues.append(
                f"generated current.zsh was rendered for host '{rendered_host}', not '{host}'"
            )
    context_file = _context_runtime_file(output_dir, context)
    if not context_file.exists():
        issues.append(
            f"generated context file is missing for {context}: {context_file}"
        )
    if resolved_host is not None:
        for row in zsh_missing(host, context):
            issues.append(
                f"generated shell references missing managed target: {row['target']}"
            )
    if context in {"termux-root", "sudo", "root-login"} or context.startswith(
        "chroot-root:"
    ):
        completion_file = _context_runtime_file(output_dir, context)
        if (
            completion_file.exists()
            and "completions disabled by default for admin/root context"
            not in completion_file.read_text(encoding="utf-8")
        ):
            issues.append(
                f"context {context} is expected to keep completions minimal by default"
            )
    return issues


def zsh_doctor(host: str, context: str = "user") -> list[str]:
    return startup_doctor(host, context)


def tool_show(
    name: str, host: str | None = None, context: str = "user"
) -> dict[str, Any]:
    resolved_host = host or get_host()
    for tool in tool_rows(resolved_host, context):
        if tool["name"] == name:
            return tool
    raise ValueError(f"Tool '{name}' not found")


def tool_doctor(
    name: str | None = None, host: str | None = None, context: str = "user"
) -> list[dict[str, Any]]:
    rows = tool_rows(host or get_host(), context)
    if name:
        rows = [row for row in rows if row["name"] == name]
        if not rows:
            raise ValueError(f"Tool '{name}' not found")
    issues: list[dict[str, Any]] = []
    for tool in rows:
        detect = dict(tool.get("detect", {}) or {})
        init = dict(tool.get("init", {}) or {})
        problems: list[str] = []
        if detect.get("command") and not tool.get("available", False):
            problems.append(f"missing command: {detect.get('command')}")
        if init.get("mode") == "eval" and not init.get("use_smartcache", True):
            problems.append("eval init does not use smart_eval")
        if not dict(tool.get("install", {}) or {}).get("command"):
            problems.append("missing install command")
        if not dict(tool.get("update", {}) or {}).get("command"):
            problems.append("missing update command")
        if not dict(tool.get("uninstall", {}) or {}).get("command"):
            problems.append("missing uninstall command")
        issues.append(
            {
                "name": tool["name"],
                "available": tool["available"],
                "active_for_host": tool["active_for_host"],
                "phase": tool["phase"],
                "order": tool["order"],
                "problems": problems,
            }
        )
    return issues


def _find_plugin(
    groups: dict[str, Any], plugin_name: str, group_filter: str | None = None
) -> tuple[str, dict[str, Any], int]:
    matches: list[tuple[str, dict[str, Any], int]] = []
    for group_name, group in groups.items():
        if group_filter and group_name != group_filter:
            continue
        if not isinstance(group, dict):
            continue
        for index, plugin in enumerate(group.get("plugins", []) or []):
            if not isinstance(plugin, dict):
                continue
            name = plugin.get("plugin")
            if name == plugin_name or (
                isinstance(name, str) and name.split("/")[-1] == plugin_name
            ):
                matches.append((group_name, plugin, index))
    if not matches:
        raise ValueError(f"Plugin '{plugin_name}' not found")
    if len(matches) > 1:
        raise ValueError(
            f"Plugin '{plugin_name}' is ambiguous; use the full plugin name or --group"
        )
    return matches[0]


def set_mode(mode: str) -> dict[str, Any]:
    if mode not in {"groups", "individual"}:
        raise ValueError("mode must be 'groups' or 'individual'")
    data = load_zsh_plugins_manifest()
    data["mode"] = mode
    save_zsh_plugins_manifest(data)
    return {"mode": mode}


def set_plugin_enabled(
    plugin_name: str,
    enabled: bool | None = None,
    toggle: bool = False,
    group: str | None = None,
    host: str | None = None,
    context: str | None = None,
) -> dict[str, Any]:
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    group_name, plugin, _ = _find_plugin(groups, plugin_name, group)
    _set_scoped_enabled(
        plugin, enabled=enabled, toggle=toggle, host=host, context=context
    )
    save_zsh_plugins_manifest(data)
    return {"group": group_name, "plugin": plugin["plugin"]}


def set_plugins_enabled_by_pattern(
    pattern: str,
    *,
    enabled: bool | None = None,
    toggle: bool = False,
    host: str | None = None,
    context: str | None = None,
    group: str | None = None,
) -> list[dict[str, Any]]:
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    updates: list[dict[str, Any]] = []
    for group_name, group_entry in groups.items():
        if not isinstance(group_entry, dict) or (group and group_name != group):
            continue
        for plugin in group_entry.get("plugins", []) or []:
            if not isinstance(plugin, dict):
                continue
            name = str(plugin.get("plugin", ""))
            if not _plugin_name_matches_pattern(name, pattern):
                continue
            _set_scoped_enabled(
                plugin, enabled=enabled, toggle=toggle, host=host, context=context
            )
            updates.append({"group": group_name, "plugin": name})
    if not updates:
        raise ValueError(f"No plugins matched pattern '{pattern}'")
    save_zsh_plugins_manifest(data)
    return updates


def add_plugin(
    plugin_name: str,
    group: str | None = None,
    phase: str | None = None,
    host: str | None = None,
    order: int | None = None,
    before: str | None = None,
    after: str | None = None,
) -> dict[str, Any]:
    if not isinstance(plugin_name, str) or not plugin_name.strip():
        raise ValueError("Plugin name is required unless prompted interactively")
    plugin_name = validate_plugin_id(plugin_name, "plugin")
    if before and after:
        raise ValueError("use only one of --before or --after")
    if phase is not None:
        phase = _strict_public_phase(phase)
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    group = validate_name_component(group or _default_group_name(data), "group")
    group_entry = _ensure_group(
        groups, group, phase=phase if group not in groups else None
    )
    plugins = group_entry.setdefault("plugins", [])
    if not isinstance(plugins, list):
        raise ManifestValueError(f"Group '{group}' has invalid plugin list")
    if any(
        isinstance(item, dict) and item.get("plugin") == plugin_name for item in plugins
    ):
        raise ValueError(f"Plugin '{plugin_name}' already exists in group '{group}'")
    # Manifest validation rejects duplicate identities across all groups, but fail before mutation too.
    for other_group, entry in groups.items():
        if not isinstance(entry, dict):
            continue
        if any(
            isinstance(item, dict) and item.get("plugin") == plugin_name
            for item in entry.get("plugins", []) or []
        ):
            raise ValueError(
                f"Plugin '{plugin_name}' already exists in group '{other_group}'"
            )
    if order is None:
        sibling_orders = [
            int(item.get("order", 0) or 0) for item in plugins if isinstance(item, dict)
        ]
        order = (max(sibling_orders) + 10) if sibling_orders else 10
    new_plugin: dict[str, Any] = {
        "plugin": plugin_name,
        "enabled": True,
        "order": int(order),
    }
    if phase is not None:
        new_plugin["phase"] = phase
    if host:
        new_plugin["only_hosts"] = [validate_host_id(host)]
    insert_index = len(plugins)
    anchor = before or after
    if anchor:
        for idx, other in enumerate(plugins):
            if not isinstance(other, dict):
                continue
            other_name = str(other.get("plugin", ""))
            if other_name == anchor or other_name.split("/")[-1] == anchor:
                insert_index = idx if before else idx + 1
                break
        else:
            raise ValueError(f"Anchor plugin '{anchor}' not found in group '{group}'")
    plugins.insert(insert_index, new_plugin)
    for idx, item in enumerate(plugins, start=1):
        if isinstance(item, dict):
            item["order"] = idx * 10
    save_zsh_plugins_manifest(data)
    return {"group": group, "plugin": plugin_name}


def remove_plugin(
    plugin_name: str,
    group: str | None = None,
    *,
    host: str | None = None,
    context: str | None = None,
) -> dict[str, Any]:
    if host or context:
        raise ValueError(
            "scoped plugin removal is not supported; disable it for that scope instead"
        )
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    group_name, plugin, index = _find_plugin(groups, plugin_name, group)
    groups[group_name]["plugins"].pop(index)
    save_zsh_plugins_manifest(data)
    return {"group": group_name, "plugin": plugin["plugin"]}


def remove_plugins_by_pattern(
    pattern: str, group: str | None = None
) -> list[dict[str, Any]]:
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    removed: list[dict[str, Any]] = []
    for group_name, group_entry in groups.items():
        if not isinstance(group_entry, dict):
            continue
        if group and group_name != group:
            continue
        kept = []
        for plugin in group_entry.get("plugins", []) or []:
            if not isinstance(plugin, dict):
                kept.append(plugin)
                continue
            name = str(plugin.get("plugin", ""))
            if _plugin_name_matches_pattern(name, pattern):
                removed.append({"group": group_name, "plugin": name})
            else:
                kept.append(plugin)
        group_entry["plugins"] = kept
    if not removed:
        raise ValueError(f"No plugins matched pattern '{pattern}'")
    save_zsh_plugins_manifest(data)
    return removed


def move_plugin(
    plugin_name: str,
    destination_group: str | None = None,
    source_group: str | None = None,
    before: str | None = None,
    after: str | None = None,
) -> dict[str, Any]:
    if before and after:
        raise ValueError("use only one of --before or --after")
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    group_name, plugin, index = _find_plugin(groups, plugin_name, source_group)
    destination_group = validate_name_component(
        destination_group or group_name, "destination group"
    )
    destination = _ensure_group(groups, destination_group)
    destination_plugins = destination.setdefault("plugins", [])
    if destination_group != group_name and any(
        isinstance(item, dict) and item.get("plugin") == plugin.get("plugin")
        for item in destination_plugins
    ):
        raise ValueError(
            f"Plugin '{plugin.get('plugin')}' already exists in group '{destination_group}'"
        )
    # Do not remove from source until every destination/anchor check succeeds.
    insert_index = len(destination_plugins)
    anchor_name = before or after
    if anchor_name:
        for idx, other in enumerate(destination_plugins):
            other_name = other.get("plugin") if isinstance(other, dict) else None
            if other_name == anchor_name or (
                isinstance(other_name, str) and other_name.split("/")[-1] == anchor_name
            ):
                insert_index = idx if before else idx + 1
                break
        else:
            raise ValueError(
                f"Anchor plugin '{anchor_name}' not found in group '{destination_group}'"
            )
    groups[group_name]["plugins"].pop(index)
    if destination_group == group_name and index < insert_index:
        insert_index -= 1
    destination_plugins.insert(insert_index, plugin)
    for idx, item in enumerate(destination_plugins, start=1):
        if isinstance(item, dict):
            item["order"] = idx * 10
    save_zsh_plugins_manifest(data)
    return {
        "from_group": group_name,
        "to_group": destination_group,
        "plugin": plugin["plugin"],
    }


def set_group_enabled(
    group_name: str,
    enabled: bool | None = None,
    toggle: bool = False,
    host: str | None = None,
    context: str | None = None,
) -> dict[str, Any]:
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    if group_name not in groups:
        raise ValueError(f"Group '{group_name}' not found")
    group = groups[group_name]
    _set_scoped_enabled(
        group, enabled=enabled, toggle=toggle, host=host, context=context
    )
    save_zsh_plugins_manifest(data)
    return {"group": group_name}


def add_group(
    group_name: str,
    phase: str | None = None,
    description: str | None = None,
    order: int | None = None,
) -> dict[str, Any]:
    if not isinstance(group_name, str) or not group_name.strip():
        raise ValueError("Group name is required unless prompted interactively")
    group_name = validate_name_component(group_name, "group")
    if phase is not None:
        phase = _strict_public_phase(phase)
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    if group_name in groups:
        raise ValueError(f"Group '{group_name}' already exists")
    max_order = max(
        (
            int(group.get("order", 0) or 0)
            for group in groups.values()
            if isinstance(group, dict)
        ),
        default=0,
    )
    _ensure_group(
        groups,
        group_name,
        phase=phase or "init",
        order=order if order is not None else max_order + 10,
        description=description,
    )
    save_zsh_plugins_manifest(data)
    return {"group": group_name}


def remove_group(
    group_name: str,
    *,
    replacement_default: str | None = None,
    host: str | None = None,
    context: str | None = None,
) -> dict[str, Any]:
    if host or context:
        raise ValueError(
            "scoped group removal is not supported; disable it for that scope instead"
        )
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    if group_name not in groups:
        raise ValueError(f"Group '{group_name}' not found")
    if _default_group_name(data) == group_name:
        if replacement_default is None:
            candidates = [name for name in groups if name != group_name]
            if not candidates:
                raise ValueError(
                    "cannot remove the default group without a replacement"
                )
            replacement_default = min(candidates)
        if replacement_default not in groups or replacement_default == group_name:
            raise ValueError(
                "replacement default group must name another existing group"
            )
        data["default_group"] = replacement_default
    groups.pop(group_name)
    save_zsh_plugins_manifest(data)
    return {"group": group_name, "default_group": data.get("default_group")}


def rename_group(group_name: str, new_name: str) -> dict[str, Any]:
    new_name = validate_name_component(new_name, "new group")
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    if group_name not in groups:
        raise ValueError(f"Group '{group_name}' not found")
    if new_name in groups:
        raise ValueError(f"Group '{new_name}' already exists")
    rebuilt: dict[str, Any] = {}
    for key, value in groups.items():
        rebuilt[new_name if key == group_name else key] = value
    data["groups"] = rebuilt
    if _default_group_name(data) == group_name:
        data["default_group"] = new_name
    save_zsh_plugins_manifest(data)
    return {
        "group": group_name,
        "new_group": new_name,
        "default_group": data.get("default_group"),
    }


def set_group_order(group_name: str, order: int) -> dict[str, Any]:
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    if group_name not in groups:
        raise ValueError(f"Group '{group_name}' not found")
    groups[group_name]["order"] = int(order)
    save_zsh_plugins_manifest(data)
    return {"group": group_name, "order": int(order)}


def set_plugin_order(
    plugin_name: str, order: int, group: str | None = None
) -> dict[str, Any]:
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    group_name, plugin, _ = _find_plugin(groups, plugin_name, group)
    plugin["order"] = int(order)
    save_zsh_plugins_manifest(data)
    return {"group": group_name, "plugin": plugin["plugin"], "order": int(order)}


def set_plugin_phase(
    plugin_name: str, phase: str, group: str | None = None
) -> dict[str, Any]:
    phase = _strict_public_phase(phase)
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    group_name, plugin, _ = _find_plugin(groups, plugin_name, group)
    plugin["phase"] = phase
    save_zsh_plugins_manifest(data)
    return {"group": group_name, "plugin": plugin["plugin"], "phase": phase}


def set_plugin_lucid(
    plugin_name: str, enabled: bool, group: str | None = None
) -> dict[str, Any]:
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    group_name, plugin, _ = _find_plugin(groups, plugin_name, group)
    plugin.setdefault("zinit", {})
    plugin["zinit"]["lucid"] = bool(enabled)
    save_zsh_plugins_manifest(data)
    return {"group": group_name, "plugin": plugin["plugin"], "lucid": bool(enabled)}


def set_plugin_lazy(
    plugin_name: str, wait: int, group: str | None = None
) -> dict[str, Any]:
    data = load_zsh_plugins_manifest()
    groups = _groups(data)
    group_name, plugin, _ = _find_plugin(groups, plugin_name, group)
    plugin.setdefault("zinit", {})
    plugin["zinit"]["wait"] = int(wait)
    save_zsh_plugins_manifest(data)
    return {"group": group_name, "plugin": plugin["plugin"], "wait": int(wait)}


def group_why(host: str, context: str, group_name: str | None = None) -> dict[str, Any]:
    if group_name is None:
        group_name = context
        context = "user"
    manifest = load_zsh_plugins_manifest()
    groups = _groups(manifest)
    group = groups.get(group_name)
    if not isinstance(group, dict):
        raise ManifestValueError(f"Group '{group_name}' not found")
    plugins = [row for row in plugin_rows(host, context) if row["group"] == group_name]
    return {
        "group": group_name,
        "host": host,
        "context": context,
        "enabled": bool(group.get("enabled", True)),
        "phase": _normalize_public_phase(group.get("phase"), "init"),
        "order": int(group.get("order", 0) or 0),
        "only_hosts": list(group.get("only_hosts", []) or []),
        "exclude_hosts": list(group.get("exclude_hosts", []) or []),
        "contexts": list(group.get("contexts", []) or []),
        "exclude_contexts": list(group.get("exclude_contexts", []) or []),
        "active_for_host": _entry_matches(group, host, context),
        "plugins": [plugin["plugin"] for plugin in plugins],
    }


def plugin_rows(host: str | None = None, context: str = "user") -> list[dict[str, Any]]:
    manifest = load_zsh_plugins_manifest()
    mode = _manifest_mode(manifest)
    rows: list[dict[str, Any]] = []
    for plugin in _all_plugins_raw():
        state = (
            _plugin_effective_state(plugin, host, context)
            if host is not None
            else {
                "active": bool(plugin.get("enabled", True)),
                "available": True,
                "reason": "",
            }
        )
        rows.append(
            {
                "group": plugin["group"],
                "plugin": plugin.get("plugin"),
                "host": host or "",
                "context": context,
                "enabled": bool(plugin.get("enabled", True)),
                "phase": plugin["phase"],
                "order": int(plugin.get("order", 0) or 0),
                "group_order": int(plugin.get("group_order", 0) or 0),
                "active_for_host": state["active"],
                "available": state["available"],
                "skip_reason": state["reason"],
                "exclude_hosts": list(plugin.get("exclude_hosts", []) or []),
                "only_hosts": list(plugin.get("only_hosts", []) or []),
                "exclude_contexts": list(plugin.get("exclude_contexts", []) or []),
                "contexts": list(plugin.get("contexts", []) or []),
                "mode": mode,
            }
        )
    rows.sort(
        key=lambda item: (
            PUBLIC_PHASES.index(item["phase"]),
            item["group_order"],
            item["order"],
            str(item["plugin"]),
        )
    )
    return rows


def group_rows(host: str | None = None, context: str = "user") -> list[dict[str, Any]]:
    data = load_zsh_plugins_manifest()
    rows: list[dict[str, Any]] = []
    groups = data.get("groups", {})
    for group_name, group in groups.items():
        if not isinstance(group, dict):
            continue
        rows.append(
            {
                "group": group_name,
                "host": host or "",
                "context": context,
                "enabled": bool(group.get("enabled", True)),
                "phase": _normalize_public_phase(group.get("phase"), "init"),
                "order": int(group.get("order", 0) or 0),
                "active_for_host": host is None or _entry_matches(group, host, context),
                "exclude_hosts": list(group.get("exclude_hosts", []) or []),
                "only_hosts": list(group.get("only_hosts", []) or []),
                "contexts": list(group.get("contexts", []) or []),
                "exclude_contexts": list(group.get("exclude_contexts", []) or []),
                "plugin_count": len(group.get("plugins", []) or []),
            }
        )
    rows.sort(key=lambda item: (item["order"], item["group"]))
    return rows


def _source_scope(
    config: dict[str, Any], scope_host: str | None = None
) -> dict[str, Any]:
    if scope_host:
        hosts = config.setdefault("hosts", {})
        host_entry = hosts.setdefault(scope_host, {})
        return host_entry.setdefault("files", {})
    return config.setdefault("common", {})


def _find_source_entry(
    config: dict[str, Any], logical_name: str, scope_host: str | None = None
) -> tuple[dict[str, Any], str]:
    if scope_host:
        host_files = ((config.get("hosts", {}) or {}).get(scope_host, {}) or {}).get(
            "files", {}
        ) or {}
        entry = host_files.get(logical_name)
        if not isinstance(entry, dict):
            raise ValueError(
                f"Source '{logical_name}' not found in host scope '{scope_host}'"
            )
        return entry, logical_name
    common = config.get("common", {}) or {}
    entry = common.get(logical_name)
    if not isinstance(entry, dict):
        raise ManifestValueError(f"Source '{logical_name}' not found in common scope")
    return entry, logical_name


def source_rows(host: str, context: str = "user") -> list[dict[str, Any]]:
    return [
        row
        for row in source_order(host, context)
        if row.get("category") in {"sourcing", "home_sourcing"}
    ]


def set_source_order(
    logical_name: str, order: int, scope_host: str | None = None
) -> dict[str, Any]:
    config = _load_dotclirc()
    entry, name = _find_source_entry(config, logical_name, scope_host)
    entry["order"] = int(order)
    if scope_host:
        save_dotclirc_fragment(config, "host", scope_host, config_file())
    else:
        save_dotclirc_fragment(config, "common", path=config_file())
    return {"logical_name": name, "order": int(order), "host": scope_host or ""}


def set_source_phase(
    logical_name: str, phase: str, scope_host: str | None = None
) -> dict[str, Any]:
    phase = _strict_public_phase(phase)
    config = _load_dotclirc()
    entry, name = _find_source_entry(config, logical_name, scope_host)
    entry["phase"] = phase
    if scope_host:
        save_dotclirc_fragment(config, "host", scope_host, config_file())
    else:
        save_dotclirc_fragment(config, "common", path=config_file())
    return {"logical_name": name, "phase": phase, "host": scope_host or ""}


def move_source(
    logical_name: str,
    before: str | None = None,
    after: str | None = None,
    scope_host: str | None = None,
) -> dict[str, Any]:
    if bool(before) == bool(after):
        raise ValueError("exactly one of --before or --after is required")
    config = _load_dotclirc()
    entry, name = _find_source_entry(config, logical_name, scope_host)
    compare_entry, _ = _find_source_entry(config, before or after or "", scope_host)
    base_order = int(
        compare_entry.get("order", _infer_order(compare_entry, before or after or ""))
        or 0
    )
    entry["order"] = base_order - 5 if before else base_order + 5
    if scope_host:
        save_dotclirc_fragment(config, "host", scope_host, config_file())
    else:
        save_dotclirc_fragment(config, "common", path=config_file())
    return {
        "logical_name": name,
        "order": int(entry["order"]),
        "host": scope_host or "",
    }


def normalize_sources(write_filename_prefixes: bool = False) -> list[dict[str, Any]]:
    config = _load_dotclirc()
    changes: list[dict[str, Any]] = []
    touched_common = False
    touched_hosts: set[str] = set()
    scopes: list[tuple[str | None, dict[str, Any]]] = [
        (None, config.get("common", {}) or {})
    ]
    for host_name, host_entry in (config.get("hosts", {}) or {}).items():
        if isinstance(host_entry, dict):
            scopes.append((host_name, host_entry.setdefault("files", {})))

    rename_plans: list[tuple[str | None, dict[str, Any], str, str, Path, Path]] = []
    transaction_roots: list[Path] = []
    for host_name, mapping in scopes:
        items = [
            (name, entry)
            for name, entry in mapping.items()
            if isinstance(entry, dict) and entry.get("category") == "sourcing"
        ]
        items.sort(key=lambda item: _infer_order(item[1], item[0]))
        for index, (name, entry) in enumerate(items, start=1):
            entry["order"] = index * 10
            if host_name:
                touched_hosts.add(host_name)
            else:
                touched_common = True
            change = {
                "logical_name": name,
                "host": host_name or "",
                "order": entry["order"],
            }
            changes.append(change)
            if not write_filename_prefixes:
                continue
            scope_root = runtime_path("dotfiles", DOTFILES_DIR) / (
                "common" if host_name is None else host_name
            )
            source = scope_root / name
            if not source.exists() and not source.is_symlink():
                continue
            suffix = re.sub(r"^\d+[-_]", "", source.name)
            new_name = f"{index * 10:02d}-{suffix}"
            if source.name == new_name:
                continue
            destination = source.with_name(new_name)
            new_key = Path(name).with_name(new_name).as_posix()
            rename_plans.append(
                (host_name, mapping, name, new_key, source, destination)
            )
            transaction_roots.extend([source, destination])
            change["new_logical_name"] = new_key

    sources = {source.absolute() for *_, source, _ in rename_plans}
    destinations: set[Path] = set()
    for *_, source, destination in rename_plans:
        absolute = destination.absolute()
        if absolute in destinations:
            raise ValueError(
                f"source normalization destination collision: {destination}"
            )
        destinations.add(absolute)
        if (
            destination.exists() or destination.is_symlink()
        ) and absolute not in sources:
            raise ValueError(
                f"source normalization would overwrite existing file: {destination}"
            )

    staging = [
        (
            source,
            source.with_name(f".{source.name}.dotcli-{uuid.uuid4().hex}.tmp"),
            destination,
        )
        for _, _, _, _, source, destination in rename_plans
    ]
    with FilesystemTransaction(
        [*transaction_roots, *(temp for _, temp, _ in staging)], collect_nested=True
    ) as tx:
        staged: list[tuple[Path, Path]] = []
        for source, temp, destination in staging:
            transaction_move(source, temp)
            staged.append((temp, destination))
        for temp, destination in staged:
            transaction_move(temp, destination)
        for _, mapping, old_key, new_key, _, _ in rename_plans:
            if old_key != new_key:
                mapping[new_key] = mapping.pop(old_key)
        if touched_common:
            save_dotclirc_fragment(config, "common", path=config_file())
        for host_name in sorted(touched_hosts):
            save_dotclirc_fragment(config, "host", host_name, config_file())
        tx.commit()
    return changes


def add_tool(
    name: str, description: str | None = None, *, interactive: bool = False
) -> dict[str, Any]:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Tool name is required")
    data = load_tools_manifest()
    tools = data.setdefault("tools", {})
    if name in tools:
        raise ValueError(f"Tool '{name}' already exists")
    tools[name] = {
        "enabled": True,
        "description": description or "",
        "phase": "completion",
        "order": 50,
        "detect": {"command": name},
        "install": {"command": ""},
        "uninstall": {"command": ""},
        "update": {"command": ""},
        "init": {"mode": "eval", "command": name, "args": [], "use_smartcache": True},
    }
    save_tools_manifest(data)
    return {"name": name}


def remove_tool(name: str) -> dict[str, Any]:
    data = load_tools_manifest()
    tools = data.setdefault("tools", {})
    if name not in tools:
        raise ValueError(f"Tool '{name}' not found")
    tools.pop(name)
    save_tools_manifest(data)
    return {"name": name}


def set_tool_enabled(
    name: str,
    enabled: bool | None = None,
    toggle: bool = False,
    host: str | None = None,
    context: str | None = None,
) -> dict[str, Any]:
    data = load_tools_manifest()
    tools = data.setdefault("tools", {})
    tool = tools.get(name)
    if not isinstance(tool, dict):
        raise ManifestValueError(f"Tool '{name}' not found")
    _set_scoped_enabled(
        tool, enabled=enabled, toggle=toggle, host=host, context=context
    )
    save_tools_manifest(data)
    return {"name": name}


def run_tool_lifecycle(name: str, action: str) -> dict[str, Any]:
    tool = tool_show(name)
    command = dict(tool.get(action, {}) or {}).get("command")
    if not command:
        raise ValueError(f"Tool '{name}' has no {action} command")
    run_cancellable(command, shell=True, check=True)
    return {"name": name, "action": action}


def _hook_blocks(content: str) -> dict[str, Any]:
    lines = content.splitlines(keepends=True)
    blocks: list[tuple[int, int]] = []
    start: int | None = None
    malformed = False
    for index, line in enumerate(lines):
        token = line.rstrip("\r\n")
        if token == HOOK_START:
            if start is not None:
                malformed = True
            else:
                start = index
        elif token == HOOK_END:
            if start is None:
                malformed = True
            else:
                blocks.append((start, index))
                start = None
    if start is not None:
        malformed = True
    return {"lines": lines, "blocks": blocks, "malformed": malformed}


def _strip_valid_hook_blocks(content: str) -> str:
    parsed = _hook_blocks(content)
    if parsed["malformed"]:
        raise ValueError(
            "Malformed Dotcli Zsh hook markers; repair orphaned/misordered markers before mutation"
        )
    remove: set[int] = set()
    for start, end in parsed["blocks"]:
        remove.update(range(start, end + 1))
    kept = [line for index, line in enumerate(parsed["lines"]) if index not in remove]
    return "".join(kept).rstrip("\n")


def hook_status(path: Path | None = None) -> dict[str, Any]:
    target = path or zshrc_file()
    if not target.exists():
        return {"status": "missing", "path": target, "installed": False}
    destination = target.resolve(strict=True) if target.is_symlink() else target
    content = destination.read_text(encoding="utf-8")
    parsed = _hook_blocks(content)
    if parsed["malformed"]:
        return {"status": "malformed", "path": target, "installed": False}
    blocks = parsed["blocks"]
    if not blocks:
        return {"status": "missing", "path": target, "installed": False}
    managed = _managed_hook_body().splitlines()
    exact = 0
    lines = content.splitlines()
    for start, end in blocks:
        if lines[start : end + 1] == managed:
            exact += 1
    if len(blocks) > 1:
        status = "duplicate"
    elif exact == 1:
        status = "installed"
    else:
        status = "stale"
    return {"status": status, "path": target, "installed": status == "installed"}


def install_hook(path: Path | None = None) -> dict[str, Any]:
    target = path or zshrc_file()
    destination = target.resolve(strict=True) if target.is_symlink() else target
    content = destination.read_text(encoding="utf-8") if destination.exists() else ""
    prefix = _strip_valid_hook_blocks(content)
    managed = _managed_hook_body()
    new_content = "\n".join(part for part in (prefix, managed) if part)
    if not new_content.endswith("\n"):
        new_content += "\n"
    atomic_write_text(destination, new_content, new_mode=0o666)
    return hook_status(target)


def remove_hook(path: Path | None = None) -> dict[str, Any]:
    target = path or zshrc_file()
    if not target.exists():
        return {"status": "missing", "path": target, "removed": False}
    destination = target.resolve(strict=True) if target.is_symlink() else target
    content = destination.read_text(encoding="utf-8")
    parsed = _hook_blocks(content)
    if parsed["malformed"]:
        raise ValueError(
            "Malformed Dotcli Zsh hook markers; refusing ambiguous removal"
        )
    if not parsed["blocks"]:
        return {"status": "missing", "path": target, "removed": False}
    new_content = _strip_valid_hook_blocks(content)
    if new_content:
        new_content += "\n"
    atomic_write_text(destination, new_content, new_mode=0o666)
    return {"status": "removed", "path": target, "removed": True}


def _parser_subcommands(*path: str) -> list[str]:
    import argparse

    from .cli.parser import build_parser

    parser = build_parser().parser
    for segment in path:
        action = next(
            (
                item
                for item in parser._actions
                if isinstance(item, argparse._SubParsersAction)
            ),
            None,
        )
        if action is None or segment not in action.choices:
            return []
        parser = action.choices[segment]
    action = next(
        (
            item
            for item in parser._actions
            if isinstance(item, argparse._SubParsersAction)
        ),
        None,
    )
    if action is None:
        return []
    hidden = {
        subaction.dest
        for subaction in action._get_subactions()
        if subaction.help is argparse.SUPPRESS
    }
    return sorted(name for name in action.choices if name not in hidden)


def completion_install_path() -> Path:
    return runtime_home() / ".completions" / "common" / "_dotcli"


def completion_script() -> str:
    return """#compdef dotcli
_dotcli_use_fzf() {
  emulate -L zsh
  local style=""
  zstyle -s ':completion:*:dotcli:*' use-fzf style || style=""
  if [[ -n "${DOTCLI_COMPLETION_FZF:-}" ]]; then
    (( $+commands[fzf] ))
    return
  fi
  case "$style" in
    1|yes|true|on)
      (( $+commands[fzf] ))
      return
      ;;
  esac
  return 1
}
_dotcli_selected_value() {
  emulate -L zsh
  local short="$1" long="$2" i
  for (( i = 2; i <= ${#words[@]}; ++i )); do
    if [[ "${words[i]}" == "$short" || "${words[i]}" == "$long" ]]; then
      print -r -- "${words[i+1]:-}"
      return
    fi
    if [[ "${words[i]}" == ${long}=* ]]; then
      print -r -- "${words[i]#*=}"
      return
    fi
  done
}
_dotcli_fetch_candidates() {
  emulate -L zsh
  local context="${1:-}"
  shift
  local selected_host selected_context
  selected_host=$(_dotcli_selected_value -H --for-host)
  selected_context=$(_dotcli_selected_value -C --context)
  local -a cmd=(command dotcli zsh completion candidates "$context")
  [[ -n "$selected_host" ]] && cmd+=(--for-host "$selected_host")
  [[ -n "$selected_context" ]] && cmd+=(--runtime-context "$selected_context")
  cmd+=("$@")
  "${cmd[@]}" 2>/dev/null
}
_dotcli_complete_candidates() {
  emulate -L zsh
  local context="${1:-}"
  shift
  local -a candidates
  candidates=("${(@f)$(_dotcli_fetch_candidates "$context" "$@")}")
  (( ${#candidates[@]} )) || return 1
  if _dotcli_use_fzf && (( ${#candidates[@]} > 1 )); then
    case "$context" in
      hosts|plugins|groups) ;;
      *) compadd -Q -- "${candidates[@]}"; return 0 ;;
    esac
    local picked
    picked=$(printf '%s\\n' "${candidates[@]}" | fzf --prompt="dotcli ${context}> " --select-1 --exit-0) || return 1
    [[ -n "$picked" ]] || return 1
    compadd -Q -- "$picked"
    return 0
  fi
  compadd -Q -- "${candidates[@]}"
}
_dotcli() {
  emulate -L zsh
  local cmd="${words[2]:-}" sub="${words[3]:-}" action="${words[4]:-}" prev="${words[CURRENT-1]:-}"
  case "$prev" in
    -H|--for-host)
      _dotcli_complete_candidates hosts
      return
      ;;
    -C|--context)
      _dotcli_complete_candidates runtime_contexts
      return
      ;;
    -g|--group)
      _dotcli_complete_candidates groups
      return
      ;;
    --review)
      return
      ;;
    --phase)
      _dotcli_complete_candidates phases
      return
      ;;
    --scope|--to)
      _dotcli_complete_candidates bin_scopes
      return
      ;;
    --kind)
      _dotcli_complete_candidates kinds
      return
      ;;
    --wake-method)
      _dotcli_complete_candidates wake_methods
      return
      ;;
    --home|--chroot-path)
      _files -/
      return
      ;;
  esac
  if (( CURRENT == 2 )); then
    _dotcli_complete_candidates commands
    return
  fi
  if (( CURRENT == 3 )); then
    case "$cmd" in
      host) _dotcli_complete_candidates host_commands; return ;;
      generate|apply) return ;;
      symlinks) compadd -Q -- info create; return ;;
      rsync) compadd -Q -- sync exec; return ;;
      git) compadd -Q -- push pull status resolve recovery continue; return ;;
      zsh) _dotcli_complete_candidates zsh_commands; return ;;
      tool) _dotcli_complete_candidates tool_commands; return ;;
      bin) _dotcli_complete_candidates bin_commands; return ;;
      completion) _dotcli_complete_candidates completion_commands; return ;;
      alias) _dotcli_complete_candidates alias_commands; return ;;
      env) _dotcli_complete_candidates env_commands; return ;;
      function) _dotcli_complete_candidates function_commands; return ;;
    esac
  fi
  if (( CURRENT == 4 )); then
    case "$cmd:$sub" in
      host:show|host:remove|host:edit)
        _dotcli_complete_candidates managed_hosts
        return
        ;;
      zsh:completion)
        _dotcli_complete_candidates zsh_completion_commands
        return
        ;;
      zsh:zinit)
        _dotcli_complete_candidates zsh_zinit_commands
        return
        ;;
      zsh:plugins)
        _dotcli_complete_candidates zsh_plugin_commands
        return
        ;;
      zsh:groups)
        _dotcli_complete_candidates zsh_group_commands
        return
        ;;
      zsh:startup)
        _dotcli_complete_candidates zsh_startup_commands
        return
        ;;
      zsh:sources)
        _dotcli_complete_candidates zsh_sources_commands
        return
        ;;
      zsh:mode)
        _dotcli_complete_candidates zsh_mode_commands
        return
        ;;
      tool:list|tool:doctor|tool:checklist)
        return
        ;;
      tool:show|tool:remove|tool:enable|tool:disable|tool:toggle|tool:install|tool:uninstall|tool:update)
        _dotcli_complete_candidates tools
        return
        ;;
      completion:list|completion:doctor|completion:inventory|completion:checklist)
        return
        ;;
      completion:show|completion:edit|completion:remove|completion:rename|completion:move|completion:enable|completion:disable|completion:toggle|completion:generate)
        _dotcli_complete_candidates completions
        return
        ;;
      bin:list|bin:doctor|bin:inventory|bin:orphaned|bin:checklist|bin:shadow-map)
        return
        ;;
      bin:show|bin:edit|bin:remove|bin:rename|bin:move|bin:enable|bin:disable|bin:toggle|bin:backup|bin:restore)
        _dotcli_complete_candidates binaries
        return
        ;;
      alias:list|alias:doctor|alias:inventory|alias:checklist|env:list|env:doctor|env:inventory|env:checklist|function:list|function:doctor|function:inventory|function:checklist)
        return
        ;;
      alias:show|alias:remove|alias:rename|alias:move|alias:enable|alias:disable|alias:toggle)
        _dotcli_complete_candidates aliases
        return
        ;;
      env:show|env:remove|env:rename|env:move|env:enable|env:disable|env:toggle)
        _dotcli_complete_candidates env_names
        return
        ;;
      function:show|function:remove|function:rename|function:move|function:enable|function:disable|function:toggle)
        _dotcli_complete_candidates functions
        return
        ;;
    esac
  fi
  case "$cmd:$sub:$action" in
    zsh:sources:why|zsh:sources:order|zsh:sources:phase|zsh:sources:move)
      if (( CURRENT == 5 )); then
        _dotcli_complete_candidates source_names
        return
      fi
      ;;
    zsh:zinit:why)
      if (( CURRENT == 5 )); then
        _dotcli_complete_candidates plugins
        return
      fi
      ;;
    zsh:plugins:enable|zsh:plugins:disable|zsh:plugins:toggle|zsh:plugins:remove|zsh:plugins:move|zsh:plugins:why|zsh:plugins:order|zsh:plugins:lucid|zsh:plugins:lazy|zsh:plugins:phase|zsh:plugins:checklist)
      if (( CURRENT == 5 )); then
        _dotcli_complete_candidates plugins
        return
      fi
      ;;
    zsh:groups:enable|zsh:groups:disable|zsh:groups:toggle|zsh:groups:remove|zsh:groups:rename|zsh:groups:why|zsh:groups:order|zsh:groups:checklist)
      if (( CURRENT == 5 )); then
        _dotcli_complete_candidates groups
        return
      fi
      ;;
    zsh:startup:why)
      if (( CURRENT == 5 )); then
        _dotcli_complete_candidates startup_targets
        return
      fi
      ;;
  esac
}
compdef _dotcli dotcli
"""


def completion_install(path: Path | None = None) -> dict[str, Any]:
    target = path or completion_install_path()
    ensure_transaction_directory(target.parent)
    atomic_write_text(target, completion_script(), new_mode=0o666)
    return {"status": "installed", "path": target, "installed": True}


def _filter_completion_items(items: list[str], query: str | None = None) -> list[str]:
    if not query:
        return sorted(dict.fromkeys(items))
    lowered = query.lower()
    return sorted(dict.fromkeys(item for item in items if lowered in item.lower()))


def completion_candidates(
    context: str,
    query: str | None = None,
    *,
    host: str | None = None,
    runtime_context: str | None = None,
) -> list[str]:
    context_name = (context or "").strip().lower()
    parser_contexts = {
        "commands": (),
        "host_commands": ("host",),
        "zsh_commands": ("zsh",),
        "zsh_completion_commands": ("zsh", "completion"),
        "zsh_plugin_commands": ("zsh", "plugins"),
        "zsh_group_commands": ("zsh", "groups"),
        "zsh_zinit_commands": ("zsh", "zinit"),
        "zsh_startup_commands": ("zsh", "startup"),
        "zsh_sources_commands": ("zsh", "sources"),
        "zsh_mode_commands": ("zsh", "mode"),
        "tool_commands": ("tool",),
        "bin_commands": ("bin",),
        "completion_commands": ("completion",),
        "alias_commands": ("alias",),
        "env_commands": ("env",),
        "function_commands": ("function",),
    }
    if context_name in parser_contexts:
        return _filter_completion_items(
            _parser_subcommands(*parser_contexts[context_name]), query
        )
    simple_contexts = {
        "phases": list(PUBLIC_PHASES),
        "tool_init_modes": ["eval", "source_file", "export", "path", "function"],
        "bin_scopes": ["common", "host"],
        "bin_interpreters": list(DEFAULT_INTERPRETERS),
        "bin_completion_kinds": list(DEFAULT_COMPLETION_KINDS),
        "kinds": ["workstation", "remote", "termux", "chroot"],
        "wake_methods": ["wol", "ssh", "command"],
    }
    if context_name in simple_contexts:
        return _filter_completion_items(simple_contexts[context_name], query)
    if context_name in {"hosts", "managed_hosts"}:
        hosts = _load_hosts_config()
        names = (
            enabled_host_names(hosts)
            if context_name == "hosts"
            else configured_host_names(hosts)
        )
        return _filter_completion_items(names, query)
    if context_name == "plugins":
        return _filter_completion_items(
            [str(row["plugin"]) for row in plugin_rows() if row.get("plugin")],
            query,
        )
    if context_name == "groups":
        return _filter_completion_items(
            [str(row["group"]) for row in group_rows() if row.get("group")],
            query,
        )
    if context_name == "tools":
        return _filter_completion_items(
            [str(row["name"]) for row in tool_rows()], query
        )
    if context_name == "binaries":
        return _filter_completion_items(
            binary_names(include_completion_assets=False), query
        )
    if context_name == "completions":
        return _filter_completion_items(completion_names(), query)
    if context_name == "bin_tags":
        return _filter_completion_items(
            binary_tags(include_completion_assets=False), query
        )
    if context_name == "aliases":
        return _filter_completion_items(shell_asset_names("alias"), query)
    if context_name == "env_names":
        return _filter_completion_items(shell_asset_names("env"), query)
    if context_name == "functions":
        return _filter_completion_items(shell_asset_names("function"), query)
    if context_name == "alias_tags":
        return _filter_completion_items(shell_asset_tags("alias"), query)
    if context_name == "env_tags":
        return _filter_completion_items(shell_asset_tags("env"), query)
    if context_name == "function_tags":
        return _filter_completion_items(shell_asset_tags("function"), query)
    if context_name == "source_names":
        target_host = host or get_host()
        target_context = runtime_context or "user"
        return _filter_completion_items(
            [
                str(row["logical_name"])
                for row in source_rows(target_host, target_context)
            ],
            query,
        )
    if context_name == "runtime_contexts":
        config = _load_dotclirc()
        manifest = load_zsh_plugins_manifest()
        return _filter_completion_items(
            _discover_contexts(config, manifest, host or get_host()), query
        )
    if context_name == "startup_targets":
        target_host = host or get_host()
        target_context = runtime_context or "user"
        return _filter_completion_items(
            [
                str(item["logical_name"])
                for item in source_order(target_host, target_context)
                if item.get("logical_name")
            ],
            query,
        )
    return []


def completion_doctor(host: str, context: str | None = None) -> list[str]:
    runtime = resolve_runtime(host, context)
    context = runtime["context"]
    issues = startup_doctor(host, context)
    zshrc = zshrc_file()
    status = hook_status(zshrc)
    if status["status"] == "missing":
        issues.append("~/.zshrc does not contain the dotcli managed hook")
    elif status["status"] == "stale":
        issues.append(
            "~/.zshrc contains a stale dotcli hook; run `dotcli zsh hook install`"
        )
    generated = generated_shell_file("current.zsh")
    if not generated.exists() and not any(
        "generated current.zsh is missing" in issue for issue in issues
    ):
        issues.append("generated current.zsh is missing; run `dotcli zsh render`")
    completion_target = completion_install_path()
    if not completion_target.exists():
        issues.append(
            f"dotcli completion file is missing at {completion_target}; run `dotcli zsh completion install`"
        )
    if zshrc.exists():
        content = zshrc.read_text(encoding="utf-8")
        generated_content = (
            generated.read_text(encoding="utf-8") if generated.exists() else ""
        )
        generated_post = generated_shell_file("post_completion.sh")
        generated_post_content = (
            generated_post.read_text(encoding="utf-8")
            if generated_post.exists()
            else ""
        )
        if (
            "compinit" not in content
            and "compinit" not in generated_content
            and "compinit" not in generated_post_content
        ):
            issues.append("~/.zshrc does not appear to run compinit")
        if "zinit" not in content and "ZINIT_HOME" not in generated_content:
            issues.append(
                "zinit bootstrap was not detected in ~/.zshrc or generated files"
            )
    else:
        issues.append("~/.zshrc does not exist")
    context_file = generated_shell_file(_context_filename(context))
    if context_file.exists():
        pre_content = context_file.read_text(encoding="utf-8")
        if ".completions/common" not in pre_content:
            issues.append(
                "generated pre_zinit shell file does not add dotcli completions to fpath"
            )
    # Minimal completion policy for admin/root contexts is intentional, not an issue.
    completion_plugins = [
        row for row in plugin_rows(host, context) if row["phase"] == "completion"
    ]
    if not completion_plugins and context == "user":
        issues.append(
            f"no completion-phase plugins resolve for host '{host}' context '{context}'"
        )
    if generated.exists() and completion_target.exists():
        completion_content = completion_target.read_text(encoding="utf-8")
        if "compdef _dotcli dotcli" not in completion_content:
            issues.append(
                "installed _dotcli completion file does not define compdef for dotcli"
            )
    return issues
