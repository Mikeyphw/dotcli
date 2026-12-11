"""Transactional host registration lifecycle.

Host registration spans hosts.yaml, Dotclirc host configuration, and a host
scaffold. This service snapshots the persistent representations before commit
and restores them if any later step fails.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotcli.asset_transactions import FilesystemTransaction
from dotcli.config_validation import validate_dotclirc_config, validate_hosts_config
from dotcli.dotclirc_manager import (
    dotclirc_dir,
    dotclirc_fragments_exist,
    remove_dotclirc_host_fragment,
    save_dotclirc,
    save_dotclirc_fragment,
)
from dotcli.errors import NotFoundError, ValidationError
from dotcli.invariants import validate_host_id, validate_host_identities
from dotcli.read_only_config import load_dotclirc_read_only, load_mapping_read_only
from dotcli.services.dotclirc import (
    dotclirc_host_file,
    fragment_mutation_paths,
    single_fragment_mutation_paths,
)
from dotcli.services.hosts import (
    metadata_from_values,
    plan_host_scaffold,
    register_host,
    remove_host,
    write_hosts_manifest,
)


@dataclass(frozen=True)
class HostLifecyclePlan:
    action: str
    host: str
    hosts_path: Path
    config_path: Path
    host_root: Path
    updated_hosts: dict[str, dict[str, Any]]
    updated_dotclirc: dict[str, Any]
    scaffold: dict[str, list[Path]] | None = None
    changed: bool = True


def _copy_dotclirc(config: Mapping[str, Any]) -> dict[str, Any]:
    common = config.get("common", {}) or {}
    hosts = config.get("hosts", {}) or {}
    return {
        "common": dict(common) if isinstance(common, Mapping) else common,
        "hosts": (
            {
                str(name): dict(value) if isinstance(value, Mapping) else value
                for name, value in hosts.items()
            }
            if isinstance(hosts, Mapping)
            else hosts
        ),
    }


HOST_METADATA_KEYS = {
    "enabled",
    "ssh_host",
    "chroot_path",
    "kind",
    "wake_method",
    "wake_port",
    "ip",
    "port",
    "user",
    "home",
}


def _host_metadata(record: Mapping[str, Any]) -> dict[str, Any]:
    return {key: record[key] for key in HOST_METADATA_KEYS if key in record}


def synchronize_host_authority(
    hosts_data: Mapping[str, Mapping[str, Any]], dotclirc_data: Mapping[str, Any]
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Return hosts.yaml as metadata authority plus mirrored Dotclirc metadata.

    Dotclirc host fragments historically duplicated host metadata. Hosts.yaml is
    now authoritative: mismatched duplicate metadata is rejected, missing mirror
    fields are repaired in the candidate state, and host ID collisions are caught
    before any write.
    """
    try:
        hosts = {
            validate_host_id(name): dict(value) for name, value in hosts_data.items()
        }
        validate_host_identities(hosts, "hosts")
        validate_hosts_config(hosts, Path("hosts.yaml"))
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    dotclirc = _copy_dotclirc(dotclirc_data)
    host_entries = dotclirc.setdefault("hosts", {})
    if not isinstance(host_entries, dict):
        raise ValidationError("Dotclirc hosts must be a mapping")

    for host_name, host_value in list(host_entries.items()):
        try:
            host = validate_host_id(host_name)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if not isinstance(host_value, Mapping):
            continue
        duplicate_metadata = _host_metadata(host_value)
        if host in hosts and duplicate_metadata:
            canonical = hosts[host]
            mismatches = [
                key
                for key, value in duplicate_metadata.items()
                if canonical.get(key) != value
            ]
            if mismatches:
                joined = ", ".join(sorted(mismatches))
                raise ValidationError(
                    f"Host metadata conflict for {host}: {joined} differs "
                    "between hosts.yaml and Dotclirc"
                )

    for host, metadata in hosts.items():
        existing = host_entries.get(host)
        if isinstance(existing, Mapping):
            merged = dict(existing)
        else:
            merged = {"files": {}}
        merged.update(_host_metadata(metadata))
        merged.setdefault("files", {})
        host_entries[host] = merged

    validate_dotclirc_config(dotclirc, Path("dotclirc"))
    return hosts, dotclirc


def load_host_inputs_read_only(
    *,
    hosts_path: Path,
    legacy_hosts_paths: list[Path],
    config_path: Path,
    legacy_config_paths: list[Path],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    hosts = load_mapping_read_only(
        hosts_path,
        legacy_hosts_paths,
        validate_hosts_config,
    )
    dotclirc = load_dotclirc_read_only(config_path, legacy_config_paths)
    return synchronize_host_authority(hosts, dotclirc)


def plan_host_add(
    *,
    host_name: str,
    hosts_data: Mapping[str, Mapping[str, Any]],
    dotclirc_data: Mapping[str, Any],
    hosts_path: Path,
    config_path: Path,
    dotfiles_dir: Path,
    user: str,
    ip: str,
    port: int,
    home: str,
    disabled: bool = False,
    kind: str | None = None,
    ssh_host: str | None = None,
    chroot_path: str | None = None,
    wake_method: str | None = None,
    wake_port: int | None = None,
    update: bool = False,
    force: bool = False,
    ensure_host_block=None,
) -> HostLifecyclePlan:
    try:
        host = validate_host_id(host_name, "Host name")
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    metadata = metadata_from_values(
        user=user,
        ip=ip,
        port=port,
        home=home,
        disabled=disabled,
        kind=kind,
        ssh_host=ssh_host,
        chroot_path=chroot_path,
        wake_method=wake_method,
        wake_port=wake_port,
    )
    updated_hosts = register_host(
        hosts_data=hosts_data,
        host_name=host,
        metadata=metadata,
        update=update,
        force=force,
    )
    _, updated_dotclirc = synchronize_host_authority(updated_hosts, dotclirc_data)
    if ensure_host_block is None:
        raise ValidationError("Host block planner is required")
    ensure_host_block(updated_dotclirc, host)
    scaffold = plan_host_scaffold(
        host,
        dotfiles_dir=dotfiles_dir,
        metadata=updated_hosts.get(host, {}),
        force=force,
        dry_run=True,
    )
    return HostLifecyclePlan(
        action="add",
        host=host,
        hosts_path=Path(hosts_path),
        config_path=Path(config_path),
        host_root=Path(dotfiles_dir) / host,
        updated_hosts=updated_hosts,
        updated_dotclirc=updated_dotclirc,
        scaffold=scaffold,
    )


def plan_host_remove(
    *,
    host_name: str,
    hosts_data: Mapping[str, Mapping[str, Any]],
    dotclirc_data: Mapping[str, Any],
    hosts_path: Path,
    config_path: Path,
    dotfiles_dir: Path,
    if_exists: bool = False,
) -> HostLifecyclePlan:
    try:
        host = validate_host_id(host_name, "Host name")
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    updated_dotclirc = _copy_dotclirc(dotclirc_data)
    host_entries = updated_dotclirc.get("hosts", {}) or {}
    in_hosts_manifest = host in hosts_data
    in_dotclirc = isinstance(host_entries, dict) and host in host_entries

    if not in_hosts_manifest and not in_dotclirc:
        if not if_exists:
            raise NotFoundError(f"Host not found: {host}")
        return HostLifecyclePlan(
            action="remove",
            host=host,
            hosts_path=Path(hosts_path),
            config_path=Path(config_path),
            host_root=Path(dotfiles_dir) / host,
            updated_hosts={
                validate_host_id(name): dict(value)
                for name, value in hosts_data.items()
            },
            updated_dotclirc=updated_dotclirc,
            changed=False,
        )

    # Removal remains convergent for partial states: a host that exists in either
    # authority should be driven to absent in both authorities.  Only the
    # both-missing case is a failure by default.
    if in_hosts_manifest:
        updated_hosts = remove_host(hosts_data=hosts_data, host_name=host)
    else:
        updated_hosts = {
            validate_host_id(name): dict(value) for name, value in hosts_data.items()
        }
    if isinstance(host_entries, dict):
        host_entries.pop(host, None)
    return HostLifecyclePlan(
        action="remove",
        host=host,
        hosts_path=Path(hosts_path),
        config_path=Path(config_path),
        host_root=Path(dotfiles_dir) / host,
        updated_hosts=updated_hosts,
        updated_dotclirc=updated_dotclirc,
        changed=True,
    )


def _preflight_parent(path: Path) -> None:
    parent = path.parent
    probe = parent
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    if not probe.exists() or not probe.is_dir():
        raise ValidationError(f"No writable parent exists for {path}")
    if not os.access(probe, os.W_OK | os.X_OK):
        raise ValidationError(f"Parent is not writable for {path}: {probe}")


def apply_host_add(plan: HostLifecyclePlan, *, force: bool = False) -> Path:
    if plan.action != "add":
        raise ValidationError("Host lifecycle plan is not an add plan")
    _preflight_parent(plan.hosts_path)
    _preflight_parent(plan.config_path)
    _preflight_parent(plan.host_root)

    target = dotclirc_host_file(plan.host, plan.config_path)
    config_paths = single_fragment_mutation_paths(
        plan.updated_dotclirc, plan.config_path, target
    )
    with FilesystemTransaction(
        [plan.hosts_path, *config_paths], collect_nested=True
    ) as transaction:
        write_hosts_manifest(plan.hosts_path, plan.updated_hosts)
        fragment = save_dotclirc_fragment(
            plan.updated_dotclirc,
            "host",
            plan.host,
            plan.config_path,
        )
        plan_host_scaffold(
            plan.host,
            dotfiles_dir=plan.host_root.parent,
            metadata=plan.updated_hosts.get(plan.host, {}),
            force=force,
            dry_run=False,
        )
        transaction.commit()
    return fragment


def apply_host_remove(plan: HostLifecyclePlan) -> Path:
    if plan.action != "remove":
        raise ValidationError("Host lifecycle plan is not a remove plan")
    if not plan.changed:
        return dotclirc_dir(plan.config_path) / "hosts" / f"{plan.host}.yaml"
    _preflight_parent(plan.hosts_path)
    _preflight_parent(plan.config_path)

    target = dotclirc_host_file(plan.host, plan.config_path)
    fragmented = dotclirc_fragments_exist(plan.config_path)
    config_paths = (
        [target]
        if fragmented
        else fragment_mutation_paths(plan.updated_dotclirc, plan.config_path)
    )
    with FilesystemTransaction(
        [plan.hosts_path, *config_paths], collect_nested=True
    ) as transaction:
        write_hosts_manifest(plan.hosts_path, plan.updated_hosts)
        if fragmented:
            try:
                removed = remove_dotclirc_host_fragment(plan.host, plan.config_path)
            except FileNotFoundError:
                removed = target
        else:
            save_dotclirc(plan.updated_dotclirc, plan.config_path)
            removed = target
        transaction.commit()
    return removed


__all__ = [
    "HostLifecyclePlan",
    "apply_host_add",
    "apply_host_remove",
    "load_host_inputs_read_only",
    "plan_host_add",
    "plan_host_remove",
    "synchronize_host_authority",
]
