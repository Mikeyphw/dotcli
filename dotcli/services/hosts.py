"""Host config and scaffold services shared by CLI and future TUI."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dotcli.asset_transactions import (
    FilesystemTransaction,
    ensure_transaction_directory,
)
from dotcli.config_io import (
    atomic_write_text,
    dump_yaml,
    load_validated_yaml_with_legacy_migration,
)
from dotcli.config_validation import validate_hosts_config
from dotcli.dotclirc_manager import dotclirc_dir as _dotclirc_dir
from dotcli.dotclirc_manager import save_dotclirc_fragment as _save_dotclirc_fragment
from dotcli.errors import NotFoundError, ValidationError
from dotcli.invariants import (
    canonical_host_kind,
    enabled_host_names,
    normalize_wake_method,
    validate_host_id,
    validate_host_identities,
    validate_host_kind,
    validate_port,
)
from dotcli.paths import DOTFILES_DIR, hosts_file, legacy_hosts_files
from dotcli.runtime_context import runtime_path

# Preserve established module-level imports for existing callers.
dotclirc_dir = _dotclirc_dir
save_dotclirc_fragment = _save_dotclirc_fragment


TERMUX_HOSTS = {"termux", "termux_root"}


def _is_termux_kind(host: str, metadata: Mapping[str, Any] | None = None) -> bool:
    return canonical_host_kind(host, metadata) == "termux"


def _host_functions_template(
    host: str, metadata: Mapping[str, Any] | None = None
) -> str:
    if _is_termux_kind(host, metadata):
        return """# Host functions for {host}.

have() {{ command -v "$1" >/dev/null 2>&1; }}
alias_if_have() {{
  local name="$1"
  shift
  local bin="${{1%% *}}"
  have "$bin" || return 0
  alias "${{name}}=$*"
}}
alias_if_file() {{
  local name="$1" file="$2"
  [[ -x "$file" ]] || return 0
  alias "${{name}}=$file"
}}
alias_cd() {{
  local name="$1" path="$2"
  [[ -d "$path" ]] || return 0
  alias "${{name}}=cd -- $path"
}}
"""
    return """# Host functions for {host}.
# Shared helpers now live in pc-common.
"""


HOST_SCAFFOLD_FILES: dict[str, str] = {
    "home_sourcing/functions.sh": "# Host functions for {host}.\n",
    "home_sourcing/autostart.sh": "# Host autostart for {host}.\n",
    "home_sourcing/exports.sh": "# Host environment for {host}.\n",
    "home_sourcing/aliases.sh": "# Host aliases for {host}.\n",
    "sourcing/20-host-shell.zsh": "# Host-specific zsh state for {host}.\n",
}

TERMUX_HOST_SCAFFOLD_FILES: dict[str, str] = {
    "sourcing/15-termux-shell.zsh": "# Termux shell state for {host}.\n",
}


def load_hosts_manifest(
    path: Path | None = None, legacy_paths: list[Path] | None = None
) -> tuple[Path, dict[str, dict[str, Any]]]:
    """Load and validate the hosts manifest."""
    resolved_path = Path(path or hosts_file())
    try:
        data = load_validated_yaml_with_legacy_migration(
            resolved_path,
            legacy_paths if legacy_paths is not None else legacy_hosts_files(),
            validate_hosts_config,
        )
    except ValidationError:
        raise
    except (OSError, ValueError) as exc:
        raise ValidationError(
            f"Invalid hosts config in {resolved_path}: {exc}"
        ) from exc
    if not isinstance(data, dict):
        raise ValidationError(f"Invalid hosts config shape in {resolved_path}")
    normalized: dict[str, dict[str, Any]] = {}
    for name, metadata in data.items():
        if isinstance(metadata, dict):
            normalized[validate_host_id(name)] = dict(metadata)
    return resolved_path, normalized


def configured_hosts(data: Mapping[str, Mapping[str, Any]]) -> list[str]:
    return [validate_host_id(name) for name in data]


def enabled_hosts(data: Mapping[str, Mapping[str, Any]]) -> list[str]:
    return enabled_host_names(data)


def metadata_from_values(
    *,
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
) -> dict[str, Any]:
    """Build a validated host metadata record."""
    if not isinstance(user, str) or not user.strip():
        raise ValidationError("Host user is required")
    if not isinstance(ip, str) or not ip.strip():
        raise ValidationError("Host IP is required")
    try:
        validated_port = validate_port(port, "Host port")
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    if not isinstance(home, str) or not home.strip():
        raise ValidationError("Host home is required")

    metadata: dict[str, Any] = {
        "enabled": not disabled,
        "user": str(user),
        "ip": str(ip),
        "port": validated_port,
        "home": str(home),
    }
    optional = {
        "kind": kind,
        "ssh_host": ssh_host,
        "chroot_path": chroot_path,
        "wake_method": wake_method,
        "wake_port": wake_port,
    }
    for key, value in optional.items():
        if value is None:
            continue
        try:
            if key == "kind":
                value = validate_host_kind(value, "Host kind")
            elif key == "wake_method":
                value = normalize_wake_method(value, "Host wake_method")
            elif key == "wake_port":
                value = validate_port(value, "Host wake_port")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        metadata[key] = value
    return metadata


def register_host(
    *,
    hosts_data: Mapping[str, Mapping[str, Any]],
    host_name: str,
    metadata: Mapping[str, Any],
    update: bool = False,
    force: bool = False,
) -> dict[str, dict[str, Any]]:
    """Return updated hosts data with the host registered."""
    try:
        host_name = validate_host_id(host_name, "Host name")
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    next_data = {
        validate_host_id(name): dict(value) for name, value in hosts_data.items()
    }
    exists = isinstance(next_data.get(host_name), dict)
    if exists and not (update or force):
        raise ValidationError(f"Host already exists: {host_name}")
    if exists:
        merged = dict(next_data[host_name])
        merged.update(dict(metadata))
        next_data[host_name] = merged
    else:
        next_data[host_name] = dict(metadata)
    try:
        validate_host_identities(next_data, "hosts")
        validate_hosts_config(next_data, Path("hosts.yaml"))
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return next_data


def remove_host(
    *, hosts_data: Mapping[str, Mapping[str, Any]], host_name: str
) -> dict[str, dict[str, Any]]:
    """Return updated hosts data with the host removed."""
    try:
        host_name = validate_host_id(host_name, "Host name")
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    next_data = {
        validate_host_id(name): dict(value) for name, value in hosts_data.items()
    }
    if host_name not in next_data:
        raise NotFoundError(f"Host not found: {host_name}")
    next_data.pop(host_name, None)
    try:
        validate_host_identities(next_data, "hosts")
        validate_hosts_config(next_data, Path("hosts.yaml"))
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return next_data


def write_hosts_manifest(
    path: Path, hosts_data: Mapping[str, Mapping[str, Any]]
) -> Path:
    """Persist the hosts manifest after validating the candidate authority."""
    try:
        validate_hosts_config(dict(hosts_data), path)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    dump_yaml(path, dict(hosts_data))
    return path


def plan_host_scaffold(
    host: str,
    *,
    dotfiles_dir: Path | None = None,
    metadata: Mapping[str, Any] | None = None,
    kind: str | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> dict[str, list[Path]]:
    """Plan or apply the standard host scaffold under dotfiles/<host>."""
    try:
        host = validate_host_id(host)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    scaffold_metadata: dict[str, Any] = dict(metadata or {})
    if kind is not None:
        scaffold_metadata["kind"] = kind
    host_kind = canonical_host_kind(host, scaffold_metadata)
    host_root = (dotfiles_dir or runtime_path("dotfiles", DOTFILES_DIR)) / host
    created: list[Path] = []
    pending_dirs: list[Path] = []
    pending_files: dict[Path, str] = {}
    skipped: list[Path] = []
    overwritten: list[Path] = []

    dir_names = ["bin", "completions"]
    if host_kind == "termux":
        dir_names.append("tasker")

    for rel_dir in dir_names:
        dir_path = host_root / rel_dir
        if dir_path.is_symlink() or (dir_path.exists() and not dir_path.is_dir()):
            raise ValidationError(f"Invalid scaffold directory: {dir_path}")
        if not dir_path.exists():
            pending_dirs.append(dir_path)
            created.append(dir_path)

    file_templates = dict(HOST_SCAFFOLD_FILES)
    if host_kind == "termux":
        file_templates.pop("sourcing/20-host-shell.zsh", None)
        file_templates.update(TERMUX_HOST_SCAFFOLD_FILES)

    for rel_path, template in file_templates.items():
        target = host_root / rel_path
        content = (
            _host_functions_template(host, scaffold_metadata).format(host=host)
            if rel_path == "home_sourcing/functions.sh"
            else template.format(host=host)
        )
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValidationError(f"Invalid scaffold file: {target}")
        for parent in target.parents:
            if parent == host_root.parent:
                break
            if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
                raise ValidationError(f"Invalid scaffold parent: {parent}")
        if target.exists():
            existing = target.read_text(encoding="utf-8")
            if existing and not force:
                skipped.append(target)
                continue
            pending_files[target] = content
            overwritten.append(target)
            continue
        pending_files[target] = content
        created.append(target)
    if not dry_run:
        with FilesystemTransaction(
            pending_files, directories=pending_dirs
        ) as transaction:
            for directory in pending_dirs:
                ensure_transaction_directory(directory)
            for target, content in pending_files.items():
                atomic_write_text(target, content)
            transaction.commit()
    return {"created": created, "skipped": skipped, "overwritten": overwritten}
