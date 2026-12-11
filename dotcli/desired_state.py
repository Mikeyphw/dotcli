"""Canonical, host-scoped desired topology; never a live mutation plan.

Only normalized public structural declarations are serialized. Command bodies,
secret references, detection values, manifest bytes and private revision hashes
are deliberately not part of the public fingerprint. M22 must bind actual
inputs and observations separately before producing an executable plan.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from . import paths, zsh
from .completion_manager import project_legacy_completion_assets
from .config_revisions import (
    ConfigurationConflict,
    configuration_revision_scope,
    verify_configuration_snapshot,
)
from .config_schemas import SCHEMA_KINDS, _sources
from .effective_config import (
    _mapping_provenance,
    _read,
    _scoped_rows,
    _select_runtime,
    _shell_rows,
)
from .errors import DotcliError
from .execution_coordinator import inspection_scope
from .runtime_context import runtime_path
from .services.symlinks import plan_symlink_intents

SCHEMA = "dotcli.desired-state.v1"


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")


@dataclass(frozen=True)
class DesiredState:
    """Immutable, canonical value shared by API and future planning consumers."""

    _canonical_state: bytes = field(repr=False)

    @classmethod
    def from_topology(cls, topology: dict[str, Any]) -> DesiredState:
        return cls(_canonical(topology))

    @property
    def status(self) -> str:
        return json.loads(self._canonical_state)["status"]

    @property
    def fingerprint(self) -> str | None:
        if self.status not in {"valid", "conflict"}:
            return None
        return hashlib.sha256(self._canonical_state).hexdigest()

    def as_dict(self) -> dict[str, Any]:
        # Decode a new copy; callers cannot mutate the snapshot through a view.
        topology = json.loads(self._canonical_state)
        fingerprint = self.fingerprint
        if fingerprint is not None:
            topology["fingerprint"] = fingerprint
        return topology


def _link_rows(docs, sources, host):
    home = runtime_path("home", paths.HOME_DIR)
    managed = runtime_path("dotfiles", paths.DOTFILES_DIR)
    intents = plan_symlink_intents(
        docs["dotclirc"],
        target_hosts=[host],
        dotfiles_dir=managed,
        home_dir=home,
    )[host]
    rows = []
    for spec in intents:
        source = spec.source.relative_to(managed).as_posix()
        target = spec.target.relative_to(home).as_posix()
        if PurePosixPath(spec.rel_path).as_posix() == "." or target == ".":
            raise ValueError("Mapping must identify a leaf below a logical root")
        rows.append(
            {
                "source": source,
                "target": target,
                "scope": spec.scope,
                "source_type": spec.file_type,
                "executable": spec.executable,
                "executable_policy": (
                    "declared" if spec.executable is not None else "infer_from_source"
                ),
                "provenance": _mapping_provenance(
                    sources["dotclirc"], spec.scope, host, paths.config_file()
                ),
            }
        )
    return sorted(rows, key=_canonical)


def _shell_resources(docs, sources, host, context):
    return {
        kind: [
            {**row, "sources": list(sources[kind]["sources"])}
            for row in _shell_rows(kind, docs[kind], host, context)
            if row["selected"]
        ]
        for kind in ("aliases", "env", "functions")
    }


def _asset_resources(docs, sources, host, context):
    legacy_names = {
        (
            name
            if entry.get("asset_kind") == "completion_only"
            else entry.get("completion_name") or name
        )
        for name, entry in (docs["binaries"].get("binaries", {}) or {}).items()
        if entry.get("asset_kind") == "completion_only" or entry.get("completion")
    }
    binaries, completions, _ = project_legacy_completion_assets(
        docs["binaries"],
        docs["completions"],
        _sources("binaries")[0],
        _sources("completions")[0],
    )
    result = {}
    for kind, document in (("binaries", binaries), ("completions", completions)):
        rows = []
        for row in _scoped_rows(kind, document, host, context):
            if not row["selected"]:
                continue
            name = row["id"]
            entry = document[kind][name]
            source = PurePosixPath(entry["source_path"]).as_posix()
            if source == ".":
                raise ValueError("Asset source must identify a repository leaf")
            provenance = (
                list(sources[kind]["sources"])
                if name in (docs[kind].get(kind, {}) or {})
                else []
            )
            if kind == "completions" and name in legacy_names:
                provenance.extend(sources["binaries"]["sources"])
            rows.append(
                {
                    "id": name,
                    "scope": row["scope"],
                    "source": source,
                    "target_name": entry.get("target_name")
                    or PurePosixPath(source).name,
                    "asset_kind": entry.get("kind")
                    or ("binary" if kind == "binaries" else "completion"),
                    "sources": sorted(set(provenance)),
                }
            )
        result[kind] = rows
    return result


def _startup_resources(docs, sources, host, context):
    tools = zsh._resolve_tools(docs["tools"], host, context, probe_availability=False)
    plugins = zsh._resolve_plugins(
        docs["zsh-plugins"], host, context, probe_availability=False
    )
    selected_tools = [tool for tool in tools if tool["active_for_host"]]
    order = zsh._source_order(
        docs["dotclirc"], host, context, tools, plugins, probe_availability=False
    )
    common = docs["dotclirc"].get("common", {}) or {}
    host_files = ((docs["dotclirc"].get("hosts", {}) or {}).get(host, {}) or {}).get(
        "files", {}
    ) or {}
    mapping_sources = {**common, **host_files}
    startup = []
    for entry in order:
        category = entry["category"]
        row = {
            "id": entry["logical_name"],
            "target": entry["target"],
            "category": category,
            "phase": entry["phase_public"],
            "order": entry["order"],
        }
        if category == "plugin":
            row["group"] = entry["group"]
            row["sources"] = list(sources["zsh-plugins"]["sources"])
        elif category == "tool":
            row["sources"] = list(sources["tools"]["sources"])
        elif category == "runtime":
            row["sources"] = []
        else:
            provenance = set()
            for key, spec in mapping_sources.items():
                if (
                    not isinstance(spec, dict)
                    or spec.get("category") != category
                    or not zsh._entry_matches(spec, host, context)
                ):
                    continue
                if category == "sourcing" and key != entry["logical_name"]:
                    continue
                if category == "home_sourcing":
                    target = spec.get("target")
                    if (
                        not isinstance(target, str)
                        or (target if target.startswith(".") else "." + target)
                        != entry["target"]
                    ):
                        continue
                path = _mapping_provenance(
                    sources["dotclirc"],
                    host if key in host_files else "common",
                    host,
                    paths.config_file(),
                )
                if path:
                    provenance.add(path)
            row["sources"] = sorted(provenance)
        startup.append((zsh._source_item_sort_key(entry), row))
    # Keep native phase and group order. Equal-order declarations are already
    # ordered by the native source key; canonicalize only otherwise equal rows.
    tool_rows = [
        {
            "id": tool["name"],
            "phase": tool["phase"],
            "order": tool["order"],
            "detection_conditions": sorted((tool.get("detect") or {}).keys()),
            "sources": list(sources["tools"]["sources"]),
        }
        for tool in selected_tools
    ]
    plugin_rows = [
        {
            "id": plugin["plugin"],
            "group": plugin["group"],
            "phase": plugin["phase_public"],
            "order": plugin["order"],
            "group_order": plugin["group_order"],
            "detection_conditions": sorted((plugin.get("detect") or {}).keys()),
            "sources": list(sources["zsh-plugins"]["sources"]),
        }
        for plugin in plugins
    ]
    return (
        tool_rows,
        plugin_rows,
        [
            row
            for _, row in sorted(
                startup, key=lambda pair: (pair[0], _canonical(pair[1]))
            )
        ],
    )


def _conflicts(links, shell, assets, plugins):
    conflicts = []
    targets = defaultdict(list)
    for row in links:
        targets[row["target"]].append(row)
    for target, rows in sorted(targets.items()):
        if len(rows) > 1:
            conflicts.append(
                {
                    "kind": "duplicate_link_target",
                    "target": target,
                    "sources": sorted({r["source"] for r in rows}),
                }
            )
        for parent in PurePosixPath(target).parents:
            if parent.as_posix() in targets:
                conflicts.append(
                    {
                        "kind": "nested_link_target",
                        "target": target,
                        "ancestor": parent.as_posix(),
                    }
                )
    for kind, rows in shell.items():
        owners = defaultdict(list)
        for row in rows:
            owners[row["name"]].append(row["id"])
        for name, ids in sorted(owners.items()):
            if len(ids) > 1:
                conflicts.append(
                    {
                        "kind": "overlapping_shell_declaration",
                        "resource": kind,
                        "name": name,
                        "declarations": sorted(ids),
                    }
                )
    # Common and host binary names may intentionally coexist on PATH; flag
    # competing declarations in the same scope, not cross-scope shadowing.
    for kind, rows in assets.items():
        owners = defaultdict(list)
        for row in rows:
            key = (
                row["scope"],
                row["target_name"],
                row["asset_kind"] if kind == "completions" else "",
            )
            owners[key].append(row["id"])
        for (scope, target, asset_kind), ids in sorted(owners.items()):
            if len(ids) > 1:
                conflicts.append(
                    {
                        "kind": "duplicate_asset_target",
                        "resource": kind,
                        "scope": scope,
                        "target": target,
                        "asset_kind": asset_kind,
                        "declarations": sorted(ids),
                    }
                )
    # Source ownership is independent of a logical alias or scope.
    owners = defaultdict(list)
    for kind, rows in assets.items():
        for row in rows:
            owners[row["source"]].append({"kind": kind, "id": row["id"]})
    for source, claims in sorted(owners.items()):
        if len(claims) > 1:
            conflicts.append(
                {
                    "kind": "duplicate_asset_source",
                    "source": source,
                    "declarations": sorted(claims, key=_canonical),
                }
            )
    owners = defaultdict(list)
    for row in plugins:
        owners[row["id"]].append(row["group"])
    for name, groups in sorted(owners.items()):
        if len(groups) > 1:
            conflicts.append(
                {"kind": "duplicate_plugin", "id": name, "groups": sorted(groups)}
            )
    return sorted(conflicts, key=_canonical)


def _failure(status: str, detail: str, section: str | None = None) -> DesiredState:
    result = {"schema": SCHEMA, "status": status, "detail": detail}
    if section is not None:
        result["section"] = section
    return DesiredState.from_topology(result)


def compile_desired_state(
    host: str | None = None, context: str | None = None
) -> DesiredState:
    """Compile an immutable snapshot using the shared configuration revision guard.

    A planning caller may establish an enclosing configuration_revision_scope
    and re-verify all inputs immediately before use. This topology is not a
    substitute for the native transaction's revision and filesystem guards.
    """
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
                return _failure("not_found", "Select a configured host.")
            host, context = selection
            stage = "dotclirc"
            links = _link_rows(docs, sources, host)
            stage = "shell_assets"
            shell = _shell_resources(docs, sources, host, context)
            stage = "assets"
            assets = _asset_resources(docs, sources, host, context)
            stage = "startup"
            tools, plugins, startup = _startup_resources(docs, sources, host, context)
            stage = "conflicts"
            conflicts = _conflicts(links, shell, assets, plugins)
            stage = "snapshot"
            topology = {
                "schema": SCHEMA,
                "status": "conflict" if conflicts else "valid",
                "runtime": {
                    "host": host,
                    "context": context,
                    "host_registered": host in docs["hosts"],
                    "host_enabled": bool(
                        docs["hosts"].get(host, {}).get("enabled", True)
                    ),
                },
                "links": links,
                "shell_assets": shell,
                **assets,
                "tools": tools,
                "plugins": plugins,
                "startup_order": startup,
                "conflicts": conflicts,
                "sources": {
                    kind: {**source, "sources": sorted(source["sources"])}
                    for kind, source in sources.items()
                },
                "scope": "configured_topology_not_live_state",
                "fingerprint_scope": "public_structural_intent_only",
                "values": "omitted",
            }
            snapshot = DesiredState.from_topology(topology)
            verify_configuration_snapshot()
            return snapshot
    except ConfigurationConflict:
        return _failure(
            "changed", "Configuration changed during inspection; reload and retry."
        )
    except (ValueError, TypeError, OSError, RuntimeError, DotcliError) as exc:
        cause = exc.__cause__
        while cause is not None:
            if isinstance(cause, ConfigurationConflict):
                return _failure(
                    "changed",
                    "Configuration changed during inspection; reload and retry.",
                )
            cause = cause.__cause__
        return _failure("invalid", "Desired state cannot be compiled safely.", stage)


def inspect_desired_state(
    host: str | None = None, context: str | None = None
) -> dict[str, Any]:
    """Serialize a fresh public view of the canonical desired-state model."""
    return compile_desired_state(host, context).as_dict()
