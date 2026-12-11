"""Service boundary for rsync orchestration."""

from __future__ import annotations

import builtins
import shlex
import subprocess
from typing import Any, Callable, TypeVar

from dotcli import rsync as legacy_rsync
from dotcli.errors import (
    ExternalServiceError,
    NotFoundError,
    OperationReportedFailure,
    PermissionError,
    ValidationError,
)

T = TypeVar("T")


def _require_success(value: T, operation: str) -> T:
    if value is False:
        raise OperationReportedFailure(f"{operation} failed")
    return value


def _map_legacy_errors(func: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    try:
        return func(*args, **kwargs)
    except FileNotFoundError as exc:
        raise NotFoundError(str(exc)) from exc
    except builtins.PermissionError as exc:
        raise PermissionError(str(exc)) from exc
    except subprocess.CalledProcessError as exc:
        raise ExternalServiceError(str(exc)) from exc
    except (ValueError, KeyError) as exc:
        raise ValidationError(str(exc)) from exc


def _require_host(host: str | None) -> str:
    text = str(host or "").strip()
    if not text:
        raise ValidationError("host is required")
    return text


def _require_command(command: list[str] | tuple[str, ...] | str | None) -> str:
    if command is None:
        raise ValidationError("command is required")
    if isinstance(command, str):
        text = command.strip()
        if not text:
            raise ValidationError("command is required")
        return text
    if not command:
        raise ValidationError("command is required")
    if not all(isinstance(part, str) and part for part in command):
        raise ValidationError("command argv must contain only non-empty strings")
    return shlex.join(list(command))


def is_termux_host(host_or_metadata):
    return _map_legacy_errors(legacy_rsync.is_termux_host, host_or_metadata)


def is_chroot_host(host_or_metadata):
    return _map_legacy_errors(legacy_rsync.is_chroot_host, host_or_metadata)


def is_termux_related_host(host_or_metadata):
    return _map_legacy_errors(legacy_rsync.is_termux_related_host, host_or_metadata)


def termux_trigger(host: str, verbose: bool = False):
    return _map_legacy_errors(legacy_rsync.termux_trigger, _require_host(host), verbose)


def get_hosts():
    return _map_legacy_errors(legacy_rsync.get_hosts)


def get_host_metadata(host: str, hosts_config: dict[str, Any] | None = None):
    return _map_legacy_errors(
        legacy_rsync.get_host_metadata, _require_host(host), hosts_config
    )


def rsync_sync(host: str, dry_run: bool = False, verbose: bool = False):
    return _require_success(
        _map_legacy_errors(
            legacy_rsync.rsync_sync, _require_host(host), dry_run, verbose
        ),
        "rsync sync",
    )


def is_host_online(host: str, verbose: bool = False):
    return _map_legacy_errors(legacy_rsync.is_host_online, _require_host(host), verbose)


def rsync_exec(host: str, command, dry_run: bool = False, verbose: bool = False):
    return _require_success(
        _map_legacy_errors(
            legacy_rsync.rsync_exec,
            _require_host(host),
            _require_command(command),
            dry_run,
            verbose,
        ),
        "rsync exec",
    )


def rsync_exec_result(host: str, command, dry_run: bool = False, verbose: bool = False):
    return _map_legacy_errors(
        legacy_rsync.rsync_exec_result,
        _require_host(host),
        _require_command(command),
        dry_run,
        verbose,
    )


def rsync_sync_result(host: str, dry_run: bool = False, verbose: bool = False):
    return _map_legacy_errors(
        legacy_rsync.rsync_sync_result,
        _require_host(host),
        dry_run,
        verbose,
    )


def select_rsync_targets(hosts, *, current, selected, all_hosts):
    return legacy_rsync.select_rsync_targets(
        hosts, current=current, selected=selected, all_hosts=all_hosts
    )


def selected_rsync_exec_result(host, command, dry_run=False, verbose=False):
    return _map_legacy_errors(
        legacy_rsync.selected_rsync_exec_result,
        _require_host(host),
        _require_command(command),
        dry_run,
        verbose,
    )


def prepare_host_batch(hosts, operation):
    return _map_legacy_errors(legacy_rsync.prepare_host_batch, hosts, operation)


def execute_host_batch(batch, call, *, succeeded):
    return _map_legacy_errors(
        legacy_rsync.execute_host_batch, batch, call, succeeded=succeeded
    )
