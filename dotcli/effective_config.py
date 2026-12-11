"""Read-only, provenance-bearing projection of configured runtime intent.

This is not a startup execution trace. Never return raw manifest objects,
commands, shell expressions, secret references, or decrypted values.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from . import paths, shell_assets, zsh
from .completion_manager import _contexts_match, project_legacy_completion_assets
from .config_io import load_yaml
from .config_revisions import (
    ConfigurationConflict,
    configuration_exists,
    configuration_fragments,
    configuration_revision_scope,
    verify_configuration_snapshot,
)
from .config_schemas import SCHEMA_KINDS, _sources, get_schema
from .errors import DotcliError
from .execution_coordinator import inspection_scope
from .invariants import resolve_configured_host, validate_context_id, validate_host_id
from .read_only_config import load_dotclirc_read_only, load_mapping_read_only
from .runtime_context import runtime_path
from .services.dotclirc import (
    dotclirc_common_file,
    dotclirc_fragments_exist,
    dotclirc_hosts_dir,
)
from .services.symlinks import _plan_target_conflicts, plan_symlinks


def _relative(path: Path) -> str:
    return path.relative_to(runtime_path("dotfiles", paths.DOTFILES_DIR)).as_posix()


def _read(kind: str) -> tuple[dict, dict]:
    spec = get_schema(kind)
    canonical, legacy = _sources(kind)
    if not spec.inspectable:
        return {}, {"status": "separate_verification", "sources": []}
    # Observe absence as well as presence, and bind fragment membership to
    # the same revision scope as the actual readers.
    present = configuration_exists(canonical)
    if kind == "dotclirc" and dotclirc_fragments_exist(canonical):
        fragments = configuration_fragments(dotclirc_hosts_dir(canonical))
        common = dotclirc_common_file(canonical)
        if configuration_exists(common):
            fragments.insert(0, common)
        data = load_dotclirc_read_only(canonical, legacy)
        return data, {
            "status": "fragments",
            "sources": [_relative(p) for p in fragments],
        }
    selected = (
        canonical
        if present
        else next((p for p in legacy if configuration_exists(p)), None)
    )
    if kind == "dotclirc":
        data = load_dotclirc_read_only(canonical, legacy)
    elif kind == "tools":
        # The runtime uses built-in defaults when the manifest is absent.
        data = zsh.load_tools_manifest(canonical)
    elif kind == "zsh-plugins":
        data = zsh.load_zsh_plugins_manifest(canonical)
    elif legacy:
        data = load_mapping_read_only(canonical, legacy, spec.validator)
    elif selected is not None:
        data = load_yaml(selected)
        spec.validator(data, selected)
    else:
        data = {}
    status = (
        "configured"
        if selected is not None
        else "builtin_defaults" if kind in {"tools", "zsh-plugins"} else "absent"
    )
    return dict(data), {
        "status": status,
        "sources": [_relative(selected)] if selected is not None else [],
    }


def _mapping_provenance(
    source: dict, scope: str, host: str, config: Path
) -> str | None:
    if source["status"] == "fragments":
        path = (
            dotclirc_common_file(config)
            if scope == "common"
            else dotclirc_hosts_dir(config) / f"{host}.yaml"
        )
        return _relative(path)
    return next(iter(source["sources"]), None)


def _shell_rows(kind: str, data: dict, host: str, context: str) -> list[dict]:
    entries = data.get(kind, {}) or {}
    rows = []
    for key, entry in sorted(
        entries.items(), key=lambda item: shell_assets._entry_sort_key(*item)
    ):
        enabled = bool(entry.get("enabled", True))
        active = shell_assets._entry_matches(entry, host, context)
        reason = (
            "selected"
            if active
            else (
                "disabled"
                if not enabled
                else (
                    "host_scope"
                    if not shell_assets._host_matches(entry, host)
                    else "context_scope"
                )
            )
        )
        row = {
            "id": key,
            "name": entry["name"],
            "scope": entry.get("scope", "common"),
            "selected": active,
            "reason": reason,
            "order": int(entry.get("order", 50) or 50),
        }
        if kind == "env":
            row["value_kind"] = (
                "encrypted_reference"
                if entry.get("secret_ref")
                else (
                    "legacy_sensitive"
                    if shell_assets._secret_like(entry["name"])
                    else "configured"
                )
            )
        rows.append(row)
    return rows


def _scoped_rows(kind: str, data: dict, host: str, context: str) -> list[dict]:
    rows = []
    for name, entry in sorted((data.get(kind, {}) or {}).items()):
        enabled = bool(entry.get("enabled", True))
        scope = entry.get("scope", "common")
        host_match = scope != "host" or entry.get("host") == host
        context_match = kind != "completions" or _contexts_match(entry, context)
        active = enabled and host_match and context_match
        rows.append(
            {
                "id": name,
                "scope": scope,
                "selected": active,
                "reason": (
                    "selected"
                    if active
                    else (
                        "disabled"
                        if not enabled
                        else "host_scope" if not host_match else "context_scope"
                    )
                ),
            }
        )
    return rows


def _select_runtime(hosts: dict, host: str | None, context: str | None):
    """Resolve inspection targets with the same host identity authority."""
    runtime = zsh.resolve_runtime(host, context)
    selected_host = validate_host_id(runtime["host"])
    selected_context = validate_context_id(runtime["context"])
    if hosts:
        selected_host = resolve_configured_host(selected_host, hosts)
    if selected_host is None or selected_host == "unknown":
        return None
    return selected_host, selected_context


def inspect_effective_configuration(
    host: str | None = None, context: str | None = None
) -> dict[str, Any]:
    """Inspect a single runtime without migration, generation or secret reads."""
    stage = "runtime"
    try:
        with inspection_scope(), configuration_revision_scope():
            docs, sources = {}, {}
            for kind in SCHEMA_KINDS:
                stage = kind
                docs[kind], sources[kind] = _read(kind)
            stage = "runtime"
            selection = _select_runtime(docs["hosts"], host, context)
            if selection is None:
                verify_configuration_snapshot()
                return {
                    "schema": "dotcli.config.effective.v1",
                    "status": "not_found",
                    "detail": (
                        "Selected host is not configured."
                        if docs["hosts"]
                        else "Select a configured host explicitly."
                    ),
                }
            selected_host, selected_context = selection
            stage = "dotclirc"
            home = runtime_path("home", paths.HOME_DIR)
            managed = runtime_path("dotfiles", paths.DOTFILES_DIR)
            plan = plan_symlinks(
                docs["dotclirc"],
                target_hosts=[selected_host],
                dotfiles_dir=managed,
                home_dir=home,
            )
            mappings = [
                {
                    "source": spec.source.relative_to(managed).as_posix(),
                    "target": str(spec.target.relative_to(home)),
                    "scope": spec.scope,
                    "type": spec.file_type,
                    "executable": spec.executable,
                    "provenance": _mapping_provenance(
                        sources["dotclirc"],
                        spec.scope,
                        selected_host,
                        paths.config_file(),
                    ),
                }
                for spec in plan[selected_host]
            ]
            conflicts = [
                {
                    "target": str(Path(row["target"]).relative_to(home)),
                    "reason": "multiple_mapping_sources",
                }
                for row in _plan_target_conflicts(plan)
            ]
            stage = "dotignore"
            ignores = docs["dotignore"]
            ignore_counts = {
                key: [
                    {"scope": scope, "count": len(section.get(key, []) or [])}
                    for scope, section in (
                        ("common", ignores.get("common", {}) or {}),
                        (
                            selected_host,
                            (ignores.get("hosts", {}) or {}).get(selected_host, {})
                            or {},
                        ),
                    )
                ]
                for key in ("mapping", "sourcing")
            }
            assets = {}
            for kind in ("aliases", "env", "functions"):
                stage = kind
                assets[kind] = _shell_rows(
                    kind, docs[kind], selected_host, selected_context
                )
            # Report overlapping active declarations, without claiming runtime
            # precedence over arbitrary sourced shell code.
            overlaps = []
            for kind, rows in assets.items():
                owners = defaultdict(list)
                for row in rows:
                    if row["selected"]:
                        owners[row["name"]].append(row["id"])
                overlaps.extend(
                    {"kind": kind, "name": name, "declarations": ids}
                    for name, ids in owners.items()
                    if len(ids) > 1
                )
            availability_scope = (
                "local"
                if zsh._host_is_local(selected_host, docs["hosts"])
                else "target_detection_deferred"
            )
            stage = "zsh-plugins"
            plugins = [
                {
                    "id": row["plugin"],
                    "group": row["group"],
                    "selected": row["active_for_host"],
                    "available": (
                        row["available"] if availability_scope == "local" else None
                    ),
                    "phase": row["phase"],
                    "order": row["order"],
                    "reason": row["skip_reason"] or "selected",
                }
                for row in zsh.plugin_rows(selected_host, selected_context)
            ]
            stage = "tools"
            tools = [
                {
                    "id": row["name"],
                    "selected": row["active_for_host"],
                    "available": (
                        row["available"] if availability_scope == "local" else None
                    ),
                    "phase": row["phase"],
                    "order": row["order"],
                    "reason": row["skip_reason"] or "selected",
                }
                for row in zsh.resolve_tools(selected_host, selected_context)
            ]
            stage = "assets"
            legacy_names = {
                (
                    name
                    if entry.get("asset_kind") == "completion_only"
                    else entry.get("completion_name") or name
                )
                for name, entry in (docs["binaries"].get("binaries", {}) or {}).items()
                if entry.get("asset_kind") == "completion_only"
                or entry.get("completion")
            }
            binaries_data, completions_data, _ = project_legacy_completion_assets(
                docs["binaries"],
                docs["completions"],
                _sources("binaries")[0],
                _sources("completions")[0],
            )
            binaries = _scoped_rows(
                "binaries", binaries_data, selected_host, selected_context
            )
            completions = _scoped_rows(
                "completions", completions_data, selected_host, selected_context
            )
            for row in completions:
                row["sources"] = (
                    list(sources["completions"]["sources"])
                    if row["id"] in (docs["completions"].get("completions", {}) or {})
                    else []
                )
                if row["id"] in legacy_names:
                    row["sources"].extend(sources["binaries"]["sources"])
                    row["legacy_projection"] = True
            stage = "startup"
            startup_order = []
            # Native source ordering merges common/host files by logical key;
            # the host declaration wins even when its context excludes it.
            common = docs["dotclirc"].get("common", {}) or {}
            host_files = (
                docs["dotclirc"].get("hosts", {}).get(selected_host, {}) or {}
            ).get("files", {}) or {}
            overrides = sorted(set(common) & set(host_files))
            for row in zsh.source_order(selected_host, selected_context):
                category = row["category"]
                if category == "plugin":
                    provenance = sources["zsh-plugins"]["sources"]
                elif category == "tool":
                    provenance = sources["tools"]["sources"]
                elif category == "runtime":
                    provenance = []
                else:
                    provenance = []
                    for key, entry in {**common, **host_files}.items():
                        if (
                            not isinstance(entry, dict)
                            or entry.get("category") != category
                            or not zsh._entry_matches(
                                entry, selected_host, selected_context
                            )
                        ):
                            continue
                        if category == "sourcing" and key != row["logical_name"]:
                            continue
                        if category == "home_sourcing":
                            target = entry.get("target")
                            if (
                                not isinstance(target, str)
                                or (target if target.startswith(".") else "." + target)
                                != row["target"]
                            ):
                                continue
                        path = _mapping_provenance(
                            sources["dotclirc"],
                            selected_host if key in host_files else "common",
                            selected_host,
                            paths.config_file(),
                        )
                        if path and path not in provenance:
                            provenance.append(path)
                startup_order.append(
                    {
                        "id": row["logical_name"],
                        "category": category,
                        "phase": row["phase_public"],
                        "order": row["order"],
                        "sources": provenance,
                    }
                )
            stage = "snapshot"
            verify_configuration_snapshot()
            return {
                "schema": "dotcli.config.effective.v1",
                "status": "conflict" if conflicts else "valid",
                "runtime": {
                    "host": selected_host,
                    "context": selected_context,
                    "host_registered": selected_host in docs["hosts"],
                    "host_enabled": bool(
                        docs["hosts"].get(selected_host, {}).get("enabled", True)
                    ),
                    "availability_scope": availability_scope,
                },
                "sources": sources,
                "mappings": mappings,
                "mapping_conflicts": conflicts,
                "ignore_counts": ignore_counts,
                "shell_assets": assets,
                "overlapping_declarations": overlaps,
                "plugins": plugins,
                "tools": tools,
                "binaries": binaries,
                "completions": completions,
                "policy_inventory": {
                    "capability_entries": len(
                        docs["capabilities"].get("assets", {}) or {}
                    ),
                    "warning_rule_groups": len(
                        docs["warnings"].get("warnings", {}) or {}
                    ),
                },
                "startup_order": startup_order,
                "startup_host_overrides": overrides,
                "values": "omitted",
                "scope": "configured_intent_not_execution",
            }
    except ConfigurationConflict:
        return {
            "schema": "dotcli.config.effective.v1",
            "status": "changed",
            "detail": "Configuration changed during inspection; reload and retry.",
        }
    except (ValueError, TypeError, OSError, RuntimeError, DotcliError) as exc:
        # Native loaders can wrap a revision conflict as a manifest error.
        cause = exc.__cause__
        while cause is not None:
            if isinstance(cause, ConfigurationConflict):
                return {
                    "schema": "dotcli.config.effective.v1",
                    "status": "changed",
                    "detail": "Configuration changed during inspection; reload and retry.",
                }
            cause = cause.__cause__
        # Parser/validator failures may embed credentials or source excerpts.
        return {
            "schema": "dotcli.config.effective.v1",
            "status": "invalid",
            "section": stage,
            "detail": "Configuration cannot be inspected safely.",
        }
