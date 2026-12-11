"""
Rsync module for syncing dotfiles and executing commands on remote hosts via SSH.
"""

from __future__ import annotations

import ipaddress
import json
import re
import shlex
import subprocess
import sys
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from pathlib import Path

from rich.console import Console

from dotcli.runtime_context import runtime_home, runtime_path

from .builder import get_host
from .cancellation import (
    checkpoint,
    ensure_cancellation_scope,
    has_uncertain_effects,
    mark_uncertain,
    note_completed,
    require_batch_reconciliation,
    run_cancellable,
    wait_or_cancel,
)
from .config_validation import format_config_error, validate_hosts_config
from .errors import ValidationError
from .execution_progress import declare_plan, execute_unit
from .invariants import enabled_host_names, validate_port
from .paths import DOTFILES_DIR, hosts_file, legacy_hosts_files, state_root
from .read_only_config import load_mapping_read_only
from .results import OperationResult
from .rsync_policy import remote_home, transfer_options, validate_source

HostRef = str | dict
TERMUX_HOST_NAMES = {"termux", "termux_root"}

SSH_CONNECT_TIMEOUT_SECONDS = 8
SSH_COMMAND_TIMEOUT_SECONDS = 60
SSH_PROBE_TIMEOUT_SECONDS = 12
WAKE_WAIT_SECONDS = 30
SEND_COMMAND_TIMEOUT_SECONDS = WAKE_WAIT_SECONDS + 10
SSH_BATCH_MODE = "yes"

CONNECTIVITY_FAILURE_MARKERS = (
    "connection timed out",
    "operation timed out",
    "connection refused",
    "no route to host",
    "network is unreachable",
    "could not resolve hostname",
    "connection closed",
    "connection reset",
    "connection failed",
)
NON_WAKE_FAILURE_MARKERS = (
    "permission denied",
    "host key verification failed",
    "remote host identification has changed",
    "too many authentication failures",
    "authentication failed",
)


@dataclass(frozen=True)
class TransportResult:
    """Captured result for a remote transport command."""

    ok: bool
    host: str
    command: tuple[str, ...]
    stdout: str = ""
    stderr: str = ""
    returncode: int | None = 0
    error: str = ""
    attempts: int = 1
    woke: bool = False
    classification: str = ""
    remote_effects_uncertain: bool = False

    @property
    def diagnostics(self) -> str:
        parts = [self.error, self.stderr, self.stdout]
        return "\n".join(part for part in parts if part).strip()


def _as_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _load_hosts_config() -> dict[str, dict]:
    try:
        data = load_mapping_read_only(
            hosts_file(), legacy_hosts_files(), validate_hosts_config
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ValueError(format_config_error(exc, hosts_file())) from exc
    return dict(data)


def _metadata_from_ref(host_or_metadata: HostRef) -> dict:
    if isinstance(host_or_metadata, dict):
        return host_or_metadata
    return get_host_metadata(str(host_or_metadata))


def _host_kind(host_or_metadata: HostRef) -> str:
    host_name = str(host_or_metadata) if isinstance(host_or_metadata, str) else ""
    metadata = _metadata_from_ref(host_or_metadata)
    return _transport_kind(host_name, metadata)


def is_termux_host(host_or_metadata: HostRef) -> bool:
    return _host_kind(host_or_metadata) == "termux"


def is_chroot_host(host_or_metadata: HostRef) -> bool:
    return _host_kind(host_or_metadata) == "chroot"


def is_termux_related_host(host_or_metadata: HostRef) -> bool:
    return is_termux_host(host_or_metadata) or is_chroot_host(host_or_metadata)


def _wake_method(host_or_metadata: HostRef) -> str:
    metadata = _metadata_from_ref(host_or_metadata)
    method = metadata.get("wake_method")
    if isinstance(method, str) and method:
        return method
    if isinstance(metadata.get("wake_port"), int):
        return "http_post"
    if is_termux_host(host_or_metadata):
        return "send_command"
    return "none"


def _uses_wake(host_or_metadata: HostRef) -> bool:
    return _wake_method(host_or_metadata) in {"http_post", "send_command"}


def _classify_failure(exc: subprocess.CalledProcessError) -> str:
    if exc.returncode != 255:
        return "command"
    # Only stderr can contain client diagnostics. Even these are not proof
    # that a remote mutation was unstarted, so never retry a mutation.
    text = _as_text(exc.stderr).casefold()
    if any(marker in text for marker in NON_WAKE_FAILURE_MARKERS):
        return (
            "identity"
            if "host key" in text or "host identification" in text
            else "authentication"
        )
    if any(marker in text for marker in CONNECTIVITY_FAILURE_MARKERS):
        return "connectivity"
    return "unknown"


def _validated_ssh_target(value: str) -> str:
    user, sep, host = value.rpartition("@")
    if sep and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", user):
        raise ValidationError("Invalid SSH user.")
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
        if ":" not in host:
            raise ValidationError("Invalid SSH IPv6 destination.")
    if ":" in host:
        if not re.fullmatch(r"[0-9a-fA-F:.]+", host):
            raise ValidationError("Invalid SSH IPv6 destination.")
        try:
            host = str(ipaddress.IPv6Address(host))
        except ValueError as exc:
            raise ValidationError("Invalid SSH IPv6 destination.") from exc
    elif not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", host):
        raise ValidationError("Invalid SSH destination; expected host or user@host.")
    return f"{user}@{host}" if sep else host


def _validated_port(port: object) -> int | None:
    if port is None:
        return None
    try:
        return validate_port(port, "SSH port", optional=True)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def _ssh_host_for(metadata: dict[str, object]) -> str | None:
    ssh_host = metadata.get("ssh_host")
    if isinstance(ssh_host, str) and ssh_host:
        return _validated_ssh_target(ssh_host)
    user = metadata.get("user")
    ip = metadata.get("ip")
    if isinstance(ip, str) and ip:
        host_part = ip
        if isinstance(user, str) and user:
            host_part = f"{user}@{host_part}"
        return _validated_ssh_target(host_part)
    return None


def _ssh_options(metadata: dict[str, object]) -> list[str]:
    return [
        "-o",
        f"ConnectTimeout={SSH_CONNECT_TIMEOUT_SECONDS}",
        "-o",
        "ConnectionAttempts=1",
        "-o",
        f"BatchMode={SSH_BATCH_MODE}",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UpdateHostKeys=no",
        "-o",
        "ControlMaster=no",
        "-o",
        "ControlPath=none",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ForwardX11=no",
        "-o",
        "PermitLocalCommand=no",
        "-o",
        "RequestTTY=no",
        "-o",
        "ServerAliveInterval=5",
        "-o",
        "ServerAliveCountMax=2",
    ]


def _ssh_command_for(
    metadata: dict[str, object], remote_command: str
) -> list[str] | None:
    ssh_target = _ssh_host_for(metadata)
    if not ssh_target:
        return None
    cmd = ["ssh", *_ssh_options(metadata)]
    port = _validated_port(metadata.get("port"))
    if port is not None:
        cmd.extend(["-p", str(port)])
    if (
        not isinstance(remote_command, str)
        or not remote_command.strip()
        or "\0" in remote_command
    ):
        raise ValidationError("Invalid remote command.")
    cmd.extend([ssh_target, remote_command])
    return cmd


def _ssh_test_cmd(metadata: dict[str, object]) -> list[str] | None:
    return _ssh_command_for(metadata, "date")


def _run_transport_command(
    cmd: list[str],
    *,
    host: str,
    timeout: float = SSH_COMMAND_TIMEOUT_SECONDS,
    mutating: bool = True,
) -> TransportResult:
    try:
        completed = run_cancellable(
            cmd,
            mutating=mutating,
            step=f"remote transport: {host}" if mutating else None,
            interactive=False,
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            errors="replace",
        )
        return TransportResult(
            ok=True,
            host=host,
            command=tuple(cmd),
            stdout=_as_text(getattr(completed, "stdout", "")),
            stderr=_as_text(getattr(completed, "stderr", "")),
            returncode=completed.returncode,
        )
    except subprocess.TimeoutExpired as exc:
        if mutating:
            mark_uncertain()
        return TransportResult(
            ok=False,
            host=host,
            command=tuple(cmd),
            stdout=_as_text(exc.stdout),
            stderr=_as_text(exc.stderr),
            returncode=None,
            error=f"Timed out after {timeout}s"
            + (
                "; remote effects may be uncertain; no automatic replay"
                if mutating
                else ""
            ),
            classification="timeout",
            remote_effects_uncertain=mutating,
        )
    except subprocess.CalledProcessError as exc:
        classification = _classify_failure(exc)
        uncertain = mutating and (
            exc.returncode == 255 or exc.returncode < 0 or cmd[0] == "rsync"
        )
        if uncertain:
            mark_uncertain()
        return TransportResult(
            ok=False,
            host=host,
            command=tuple(str(part) for part in (exc.cmd or cmd)),
            stdout=_as_text(exc.stdout),
            stderr=_as_text(exc.stderr),
            returncode=exc.returncode,
            error=(
                f"Transport exited {exc.returncode}; remote effects may be uncertain; no automatic replay"
                if uncertain
                else f"Transport exited {exc.returncode}"
            ),
            classification=classification,
            remote_effects_uncertain=uncertain,
        )
    except OSError as exc:
        return TransportResult(
            ok=False,
            host=host,
            command=tuple(cmd),
            returncode=None,
            error=str(exc),
            classification="os-error",
        )


def _print_transport_output(
    result: TransportResult, *, success_label: str | None = None
) -> None:
    console = Console()
    if result.stdout:
        console.print(result.stdout.rstrip("\n"), markup=False)
    if result.stderr:
        console.print(result.stderr.rstrip("\n"), style="yellow", markup=False)
    if success_label and result.ok:
        console.print(success_label)
    if not result.ok and result.error:
        console.print(result.error, style="red", markup=False)


def _wait_for_ssh(host: str, metadata: dict, verbose: bool, wake_label: str) -> bool:
    console = Console()
    if verbose:
        console.print(
            f"[blue]{wake_label} sent for {host}, waiting for SSH to become available[/blue]"
        )
    test_cmd = _ssh_test_cmd(metadata)
    if not test_cmd:
        if verbose:
            console.print(f"[yellow]No SSH test command available for {host}[/yellow]")
        return False
    deadline = time.monotonic() + WAKE_WAIT_SECONDS
    for _ in range(WAKE_WAIT_SECONDS):
        remaining = deadline - time.monotonic()
        if remaining <= 1:
            break
        wait_or_cancel(1, sleep=time.sleep)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        probe = _run_transport_command(
            test_cmd,
            host=host,
            timeout=min(SSH_PROBE_TIMEOUT_SECONDS, remaining),
            mutating=False,
        )
        if probe.ok:
            if verbose:
                console.print(f"[green]SSH connection to {host} restored[/green]")
            return True
        if probe.classification not in {"connectivity", "timeout"}:
            break
    if verbose:
        console.print(
            f"[red]SSH connection to {host} not restored after {wake_label}[/red]"
        )
    return False


def _http_post_termux_trigger(host: str, metadata: dict, verbose: bool) -> bool:
    console = Console()
    ip = metadata.get("ip")
    port = metadata.get("wake_port")
    if not isinstance(ip, str) or not ip or type(port) is not int:
        if verbose:
            console.print(
                f"[yellow]No IP/wake port for {host}, skipping HTTP wake trigger[/yellow]"
            )
        return False
    address = _validated_ssh_target(ip)
    if "@" in address:
        raise ValidationError("Invalid wake address.")
    _validated_port(port)
    if ":" in address:
        address = f"[{address}]"
    url = f"http://{address}:{port}"
    # A child owns the entire request deadline, including DNS, redirects,
    # slow response headers, and cancellation; no response body is needed.
    result = _run_transport_command(
        [sys.executable, "-m", "dotcli.ssh_wake", url],
        host=host,
        timeout=SSH_CONNECT_TIMEOUT_SECONDS,
    )
    if not result.ok:
        if verbose:
            _print_transport_output(result)
        return False

    return _wait_for_ssh(host, metadata, verbose, "Wake POST")


def _send_command_paths() -> list[Path]:
    return [
        runtime_path("dotfiles", DOTFILES_DIR) / "common" / "bin" / "send_command",
        runtime_home() / ".dotfiles" / "common" / "bin" / "send_command",
    ]


def _send_command_termux_trigger(host: str, metadata: dict, verbose: bool) -> bool:
    console = Console()
    send_command = next((path for path in _send_command_paths() if path.exists()), None)
    if not send_command:
        if verbose:
            console.print(f"[yellow]send_command helper not found for {host}[/yellow]")
        return False
    trigger_command = "termux-wake-lock && sshd && exit 0"
    cmd = [str(send_command)]
    ip = metadata.get("ip")
    if not isinstance(ip, str) or not ip:
        if verbose:
            console.print(
                "Configured wake IP is required; refusing helper default.", markup=False
            )
        return False
    address = _validated_ssh_target(ip)
    if "@" in address:
        raise ValidationError("Invalid wake address.")
    cmd.extend(["--ip", address, "--timeout", str(WAKE_WAIT_SECONDS), trigger_command])
    try:
        result = run_cancellable(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            interactive=False,
            timeout=SEND_COMMAND_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        mark_uncertain()
        if verbose:
            console.print(
                f"send_command wake timed out for {host}: {_as_text(exc.stderr) or _as_text(exc.stdout)}",
                style="yellow",
                markup=False,
            )
        return False
    except OSError as exc:
        if verbose:
            console.print(
                f"[yellow]send_command wake failed for {host}: {exc}[/yellow]"
            )
        return False

    if result.stdout and verbose:
        console.print(result.stdout.rstrip("\n"), markup=False)
    if result.stderr and verbose:
        console.print(result.stderr.rstrip("\n"), style="yellow", markup=False)
    if result.returncode != 0:
        mark_uncertain()
        if verbose:
            console.print(
                f"[yellow]send_command wake exited {result.returncode} for {host}[/yellow]"
            )
        return False
    return _wait_for_ssh(host, metadata, verbose, "send_command wake")


def termux_trigger(host, verbose=False, *, metadata=None):
    """Attempt to wake up a Termux host using its configured wake method."""
    console = Console()
    metadata = dict(get_host_metadata(host) if metadata is None else metadata)
    method = _wake_method({**metadata, "kind": _transport_kind(host, metadata)})
    if method == "http_post":
        return _http_post_termux_trigger(host, metadata, verbose)
    if method == "send_command":
        return _send_command_termux_trigger(host, metadata, verbose)
    if verbose:
        console.print(f"[yellow]No wake method configured for {host}[/yellow]")
    return False


def get_hosts() -> list[str]:
    """Get list of enabled hosts from hosts.yaml."""
    data = _load_hosts_config()
    return enabled_host_names(data)


def get_host_metadata(host: str, hosts_config: dict[str, dict] | None = None) -> dict:
    """Get metadata for a specific host from hosts.yaml."""
    bound = _batch_route.get()
    if bound is not None and host == bound.host:
        return json.loads(bound.metadata)
    data = _load_hosts_config() if hosts_config is None else hosts_config
    metadata = data.get(host, {})
    if metadata and not isinstance(metadata, dict):
        raise ValueError(f"Host metadata for {host} must be a mapping")
    if metadata and metadata.get("enabled") is False:
        raise ValueError(f"Host {host} is disabled")
    return dict(metadata or {})


def _transport_kind(host: str, metadata: dict) -> str:
    if metadata.get("kind"):
        return str(metadata["kind"])
    if metadata.get("chroot_path"):
        return "chroot"
    if host in TERMUX_HOST_NAMES:
        return "termux"
    return "chroot" if "chroot" in host else "standard"


def _prepare_transport(
    host: str, metadata: dict, verbose: bool, *, require_online: bool = False
) -> TransportResult | None:
    """Wake only before a live command; never replay after dispatch."""
    effective = {**metadata, "kind": _transport_kind(host, metadata)}
    wake_enabled = is_termux_related_host(effective) and _uses_wake(effective)
    if not wake_enabled and not require_online:
        return None
    cmd = _ssh_test_cmd(effective)
    if not cmd:
        return TransportResult(
            False,
            host,
            (),
            attempts=0,
            error="Missing SSH target",
            classification="config",
        )
    probe = _run_transport_command(
        cmd, host=host, timeout=SSH_PROBE_TIMEOUT_SECONDS, mutating=False
    )
    if probe.ok:
        return None
    if (
        wake_enabled
        and probe.classification == "connectivity"
        and termux_trigger(host, verbose, metadata=effective)
    ):
        return TransportResult(
            True, host, tuple(cmd), attempts=0, woke=True, classification="ready"
        )
    error = (
        "Host is offline"
        if require_online
        and not wake_enabled
        and probe.classification == "connectivity"
        else probe.error
    )
    return replace(probe, attempts=0, error=error)


def _dispatch_transport(
    cmd: list[str],
    host: str,
    metadata: dict,
    verbose: bool,
    *,
    dry_run: bool = False,
    require_online: bool = False,
) -> TransportResult:
    preparation = (
        None
        if dry_run
        else _prepare_transport(host, metadata, verbose, require_online=require_online)
    )
    if preparation is not None and not preparation.ok:
        return preparation
    checkpoint()
    result = _run_transport_command(cmd, host=host, mutating=not dry_run)
    if preparation is not None and preparation.woke:
        # attempts counts command dispatches, never readiness probes.
        result = replace(result, woke=True)
    return result


def _remote_transfer_home(metadata: dict[str, object]) -> str | None:
    if is_chroot_host(metadata):
        return remote_home(
            metadata.get("chroot_path", "/data/local/tmp/chrootubuntu/home/mike")
        )
    home = metadata.get("home")
    return remote_home(home) if home is not None else None


def rsync_sync_result(host, dry_run=False, verbose=False) -> TransportResult:
    """Sync dotfiles to a remote host using rsync over SSH and capture diagnostics."""
    console = Console()
    metadata = get_host_metadata(host)
    ssh_target = _ssh_host_for(metadata)
    if not ssh_target:
        message = f"Error: No SSH target defined for {host} in hosts.yaml"
        console.print(f"[red]{message}[/red]")
        return TransportResult(
            False, str(host), (), attempts=0, error=message, classification="config"
        )

    user, sep, address = ssh_target.rpartition("@")
    if ":" in address:
        address = f"[{address}]"
    target = f"{user}@{address}" if sep else address
    source = validate_source(
        runtime_path("dotfiles", DOTFILES_DIR), runtime_home(), state=state_root()
    )
    destination, policy = transfer_options(_remote_transfer_home(metadata))
    remote_path = f"{target}:{destination}"
    ssh_parts = ["ssh", *_ssh_options(metadata)]
    port = _validated_port(metadata.get("port"))
    if port is not None:
        ssh_parts.extend(["-p", str(port)])
    cmd = ["rsync", "-avz", "-e", shlex.join(ssh_parts), *policy]
    if dry_run:
        cmd.append("--dry-run")
    if verbose or dry_run:
        cmd.append("--verbose")
    cmd.extend(["--", str(source) + "/", remote_path])

    if verbose or dry_run:
        console.print(f"Running: {shlex.join(cmd)}", markup=False)

    result = _dispatch_transport(cmd, str(host), metadata, verbose, dry_run=dry_run)
    _print_transport_output(
        result,
        success_label=(
            None
            if dry_run or not result.ok
            else f"[green]Synced dotfiles to {host}[/green]"
        ),
    )
    return result


def rsync_sync(host, dry_run=False, verbose=False):
    return rsync_sync_result(host, dry_run=dry_run, verbose=verbose).ok


def is_host_online(host, verbose=False):
    """Check if a host is online by testing SSH connection."""
    console = Console()
    try:
        metadata = get_host_metadata(host)
    except ValueError as exc:
        if verbose:
            console.print(f"[yellow]{exc}[/yellow]")
        return False

    try:
        test_cmd = _ssh_test_cmd(metadata)
    except ValidationError as exc:
        if verbose:
            console.print(str(exc), style="yellow", markup=False)
        return False
    if not test_cmd:
        if verbose:
            console.print(f"[yellow]No SSH target for {host}, skipping[/yellow]")
        return False

    result = _run_transport_command(
        test_cmd,
        host=str(host),
        timeout=SSH_PROBE_TIMEOUT_SECONDS,
        mutating=False,
    )
    return result.ok


def _wrap_command_for_host(metadata: dict[str, object], command: str) -> str:
    if is_chroot_host(metadata):
        chroot_path = metadata.get(
            "chroot_path", "/data/local/tmp/chrootubuntu/home/mike"
        )
        return "su -c /data/local/tmp/start.sh -c " + shlex.quote(
            f"cd {shlex.quote(str(chroot_path))} && {command}"
        )
    return command


def rsync_exec_result(
    host, command, dry_run=False, verbose=False, *, require_online=False
) -> TransportResult:
    """Execute a command on a remote host via SSH and preserve stdout/stderr."""
    console = Console()
    try:
        hosts_config = _load_hosts_config()
        metadata = get_host_metadata(host, hosts_config)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        return TransportResult(
            False, str(host), (), attempts=0, error=str(exc), classification="config"
        )

    ssh_target = _ssh_host_for(metadata)
    if not ssh_target:
        message = f"Error: No SSH target defined for {host} in hosts.yaml"
        console.print(f"[red]{message}[/red]")
        return TransportResult(
            False, str(host), (), attempts=0, error=message, classification="config"
        )

    if not isinstance(command, str) or not command.strip() or "\0" in command:
        raise ValidationError("Invalid remote command.")
    wrapped_command = _wrap_command_for_host(metadata, command)
    cmd = _ssh_command_for(metadata, wrapped_command)
    if not cmd:
        message = f"Error: No SSH target defined for {host} in hosts.yaml"
        console.print(f"[red]{message}[/red]")
        return TransportResult(
            False, str(host), (), attempts=0, error=message, classification="config"
        )

    if dry_run:
        console.print(f"Running on {host}: {shlex.join(cmd)}", markup=False)
    elif verbose:
        console.print(f"Running remote command on {host}", markup=False)

    if dry_run:
        return TransportResult(
            True, str(host), tuple(cmd), attempts=0, classification="dry-run"
        )

    result = _dispatch_transport(
        cmd, str(host), metadata, verbose, require_online=require_online
    )
    _print_transport_output(result)
    if result.ok and verbose:
        console.print(f"Executed on {host}", markup=False)
    return result


def rsync_exec(host, command, dry_run=False, verbose=False):
    return rsync_exec_result(host, command, dry_run=dry_run, verbose=verbose).ok


@dataclass(frozen=True)
class HostRoute:
    host: str
    metadata: str = field(repr=False)  # private canonical configuration


_batch_route: ContextVar[HostRoute | None] = ContextVar("sync_route", default=None)


@dataclass(frozen=True)
class HostBatch:
    routes: tuple[HostRoute, ...]
    operation: str

    def assert_current(self) -> None:
        if not self.routes:
            return
        fresh = prepare_host_batch([r.host for r in self.routes], self.operation)
        if fresh != self:
            raise ValidationError("Host configuration changed after batch preflight.")

    @contextmanager
    def bind(self, host: str):
        route = next(r for r in self.routes if r.host == host)
        marker = _batch_route.set(route)
        try:
            yield
        finally:
            _batch_route.reset(marker)


def prepare_host_batch(hosts, operation: str) -> HostBatch:
    """Validate the complete selection before any network or local Git mutation.

    Duplicate configured endpoint scopes are refused, not silently attributed to
    another logical host. Explicit distinct rsync homes may share a transport.
    OpenSSH aliases/DNS are not proof of distinct physical machines.
    """
    if operation not in {"sync", "exec", "git"}:
        raise ValidationError("Unsupported synchronization operation.")
    names = list(dict.fromkeys(hosts))
    if not names:
        return HostBatch((), operation)
    config = _load_hosts_config()
    enabled = enabled_host_names(config)
    routes = []
    scopes: dict[tuple, list[tuple[str, str, str | None]]] = {}
    for host in names:
        checkpoint()
        if host not in enabled:
            raise ValidationError(f"Host {host} not found or disabled.")
        if operation == "git" and host == "local":
            raise ValidationError(
                "Remote host local conflicts with the local Git work unit."
            )
        metadata = get_host_metadata(host, config)
        target = _ssh_host_for(metadata)
        if not target:
            raise ValidationError(f"No SSH target defined for {host}.")
        user, sep, address = target.rpartition("@")
        account = user if sep else ""
        endpoint = (address.casefold(), _validated_port(metadata.get("port")) or 22)
        home = _remote_transfer_home(metadata) if operation == "sync" else None
        if operation != "sync" and is_chroot_host(metadata):
            remote_home(
                metadata.get("chroot_path", "/data/local/tmp/chrootubuntu/home/mike")
            )
        effective = {**metadata, "kind": _transport_kind(host, metadata)}
        if is_termux_related_host(effective) and _uses_wake(effective):
            ip = metadata.get("ip")
            if ip is not None and (
                not isinstance(ip, str) or not ip or "@" in _validated_ssh_target(ip)
            ):
                raise ValidationError(f"Invalid wake address for {host}.")
            if (
                _wake_method(effective) == "http_post"
                and _validated_port(metadata.get("wake_port")) is None
            ):
                raise ValidationError(f"Missing wake port for {host}.")
        for previous, previous_account, previous_home in scopes.get(endpoint, []):
            # An omitted account may resolve to the explicitly selected user.
            # Even different explicit users may share an explicit rsync home.
            if (
                operation != "sync"
                and account
                and previous_account
                and account != previous_account
            ):
                continue
            if (
                operation != "sync"
                or home is None
                or previous_home is None
                or Path(home).is_relative_to(previous_home)
                or Path(previous_home).is_relative_to(home)
            ):
                raise ValidationError(
                    f"Overlapping configured endpoints: {previous} and {host}."
                )
        scopes.setdefault(endpoint, []).append((host, account, home))
        routes.append(
            HostRoute(host, json.dumps(metadata, sort_keys=True, separators=(",", ":")))
        )
    return HostBatch(tuple(routes), operation)


@dataclass(frozen=True)
class BatchOutcome:
    target: str
    ok: bool
    result: object = None
    reason: str = ""
    uncertain: bool = False


def execute_host_batch(
    batch: HostBatch, call, *, succeeded, local=None, local_first=False
):
    """Execute once, in order; stop on uncertainty or changed route authority.

    Known failures on independent targets do not prevent other targets. No
    distributed rollback is implied. Skipped units never start in the receipt.
    """
    units = [("remote", route.host) for route in batch.routes]
    if local is not None:
        units.insert(0 if local_first else len(units), ("local", "local"))
    if not units:
        raise ValidationError("No synchronization units selected.")
    if local is not None:
        stages = (
            (("local", 1), ("remote", len(batch.routes)))
            if local_first
            else (("remote", len(batch.routes)), ("local", 1))
        )
    else:
        stages = (("remote", len(units)),)
    declare_plan(*stages)
    outcomes = []
    stopped = ""
    with ensure_cancellation_scope():

        def confirmed(result):
            if getattr(result, "remote_effects_uncertain", False):
                mark_uncertain()
            if has_uncertain_effects():
                require_batch_reconciliation()
                return False
            return succeeded(result)

        if has_uncertain_effects():
            require_batch_reconciliation()
            stopped = "Not attempted: previous effects are uncertain; reconcile before continuing."
        for kind, target in units:
            checkpoint()
            if stopped:
                outcomes.append(BatchOutcome(target, False, reason=stopped))
                continue
            try:
                batch.assert_current()
            except (ValidationError, ValueError, OSError):
                stopped = "Not attempted: host configuration changed or became invalid; review a fresh plan."
                outcomes.append(BatchOutcome(target, False, reason=stopped))
                continue
            try:
                if kind == "remote":
                    with batch.bind(target):
                        result = execute_unit(
                            kind,
                            lambda target=target: call(target),
                            succeeded=confirmed,
                        )
                else:
                    result = execute_unit(kind, local, succeeded=confirmed)
            except BaseException:
                if has_uncertain_effects():
                    require_batch_reconciliation()
                raise
            ok = confirmed(result)
            uncertain = has_uncertain_effects()
            if uncertain:
                stopped = "Not attempted: previous effects are uncertain; reconcile before continuing."
                ok = False
            elif kind == "local" and local_first and not ok:
                stopped = "Not attempted: prerequisite local Git push failed."
            if ok:
                note_completed(f"target {target}")
            outcomes.append(BatchOutcome(target, ok, result, uncertain=uncertain))
    return outcomes


def select_rsync_targets(
    hosts: list[str], *, current: str, selected: list[str], all_hosts: bool
) -> list[str]:
    """Resolve the complete selection before any remote mutation, for CLI and Web."""
    if not hosts:
        raise ValidationError("No enabled hosts found in hosts.yaml")
    if all_hosts:
        targets = sorted({host for host in hosts if host != current})
        if not targets:
            raise ValidationError(
                "No remote hosts available after excluding current host"
            )
        return targets
    targets = list(dict.fromkeys(selected))
    if not targets:
        raise ValidationError("Specify --for-host or --all-hosts")
    for host in targets:
        if host not in hosts:
            raise ValidationError(f"Host {host} not found or disabled")
    return targets


def _requested_rsync_hosts(args, hosts: list[str]) -> list[str]:
    return select_rsync_targets(
        hosts,
        current=get_host() if args.all else "",
        selected=[args.host] if args.host else [],
        all_hosts=args.all,
    )


def selected_rsync_exec_result(host, command, dry_run=False, verbose=False):
    """Shared reachability policy for explicit rsync exec operations."""
    return rsync_exec_result(
        host, command, dry_run=dry_run, verbose=verbose, require_online=True
    )


def _rsync_batch_result(outcomes, label):
    successes, failures, warnings = [], [], []
    for outcome in outcomes:
        (successes if outcome.ok else failures).append(outcome.target)
        if outcome.reason:
            warnings.append(f"{outcome.target}: {outcome.reason}")
            Console().print(warnings[-1], markup=False)
        elif getattr(outcome.result, "diagnostics", None):
            warnings.append(f"{outcome.target}: {outcome.result.diagnostics}")
        if outcome.uncertain:
            message = f"{outcome.target}: Effects uncertain; reconcile before retrying."
            warnings.append(message)
            Console().print(message, markup=False)
        if not outcome.ok and getattr(outcome.result, "error", "") == "Host is offline":
            failures[-1] = f"{outcome.target}: offline"
    if failures:
        return OperationResult.failure(
            f"{label} completed with failures",
            successes=successes,
            failures=failures,
            warnings=warnings,
        )
    return OperationResult.success(
        f"{label} completed", successes=successes, warnings=warnings
    )


def rsync_sync_main(args):
    batch = prepare_host_batch(_requested_rsync_hosts(args, get_hosts()), "sync")
    outcomes = execute_host_batch(
        batch,
        lambda host: rsync_sync_result(
            host, dry_run=args.dry_run, verbose=args.verbose
        ),
        succeeded=lambda result: result.ok,
    )
    return _rsync_batch_result(
        outcomes, "Rsync preview" if args.dry_run else "Rsync sync"
    )


def rsync_exec_main(args):
    remote_command = getattr(args, "remote_command", None)
    if (
        not isinstance(remote_command, str)
        or not remote_command.strip()
        or "\0" in remote_command
    ):
        raise ValidationError("Specify --command")
    batch = prepare_host_batch(_requested_rsync_hosts(args, get_hosts()), "exec")
    outcomes = execute_host_batch(
        batch,
        lambda host: selected_rsync_exec_result(
            host, remote_command, dry_run=args.dry_run, verbose=args.verbose
        ),
        succeeded=lambda result: result.ok,
    )
    return _rsync_batch_result(outcomes, "Rsync exec")
