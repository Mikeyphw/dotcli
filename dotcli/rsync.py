"""
Rsync module for syncing dotfiles and executing commands on remote hosts via SSH.
"""

from __future__ import annotations

import http.client
import re
import shlex
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console

from dotcli.runtime_context import runtime_home, runtime_path

from .builder import get_host
from .cancellation import checkpoint, run_cancellable, wait_or_cancel
from .config_io import load_validated_yaml_with_legacy_migration
from .config_validation import format_config_error, validate_hosts_config
from .errors import ValidationError
from .execution_progress import declare_plan, execute_unit
from .invariants import enabled_host_names
from .paths import DOTFILES_DIR, hosts_file, legacy_hosts_files
from .results import OperationResult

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
        data = load_validated_yaml_with_legacy_migration(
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
    kind = metadata.get("kind")
    if kind:
        return str(kind)
    if metadata.get("chroot_path"):
        return "chroot"
    if host_name in TERMUX_HOST_NAMES:
        return "termux"
    if "chroot" in host_name:
        return "chroot"
    return "standard"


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


def _ssh_failure_text(exc: subprocess.CalledProcessError) -> str:
    return " ".join(
        part
        for part in (
            _as_text(getattr(exc, "stderr", None)),
            _as_text(getattr(exc, "stdout", None)),
            _as_text(getattr(exc, "output", None)),
            str(exc),
        )
        if part
    ).casefold()


def _should_attempt_wake(exc: subprocess.CalledProcessError) -> bool:
    if exc.returncode != 255:
        return False
    explicit_output = " ".join(
        part
        for part in (
            _as_text(getattr(exc, "stderr", None)),
            _as_text(getattr(exc, "stdout", None)),
            _as_text(getattr(exc, "output", None)),
        )
        if part
    ).casefold()
    text = f"{explicit_output} {exc!s}".casefold()
    if any(marker in text for marker in NON_WAKE_FAILURE_MARKERS):
        return False
    if not explicit_output:
        # Older Python call sites/tests may not preserve ssh stderr on rc=255; keep
        # the legacy wake retry for opaque 255 failures while refusing known auth/key
        # failures above.
        return True
    return any(marker in text for marker in CONNECTIVITY_FAILURE_MARKERS)


def _validated_ssh_target(value: str) -> str:
    if not re.fullmatch(
        r"(?:[A-Za-z0-9_][A-Za-z0-9_.-]*@)?(?:[A-Za-z0-9_][A-Za-z0-9_.-]*|\[[0-9a-fA-F:]+\]|[0-9a-fA-F:]+)",
        value,
    ) or value.startswith("-"):
        raise ValidationError(
            "Invalid SSH destination; expected a host, address or user@host."
        )
    return value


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
    ]


def _ssh_command_for(
    metadata: dict[str, object], remote_command: str
) -> list[str] | None:
    ssh_target = _ssh_host_for(metadata)
    if not ssh_target:
        return None
    cmd = ["ssh", *_ssh_options(metadata)]
    port = metadata.get("port")
    if isinstance(port, int):
        cmd.extend(["-p", str(port)])
    cmd.extend([ssh_target, remote_command])
    return cmd


def _ssh_test_cmd(metadata: dict[str, object]) -> list[str] | None:
    return _ssh_command_for(metadata, "date")


def _run_transport_command(
    cmd: list[str],
    *,
    host: str,
    timeout: int = SSH_COMMAND_TIMEOUT_SECONDS,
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
        return TransportResult(
            ok=False,
            host=host,
            command=tuple(cmd),
            stdout=_as_text(exc.stdout),
            stderr=_as_text(exc.stderr),
            returncode=None,
            error=f"Timed out after {timeout}s",
            classification="timeout",
        )
    except subprocess.CalledProcessError as exc:
        classification = "connectivity" if _should_attempt_wake(exc) else "command"
        return TransportResult(
            ok=False,
            host=host,
            command=tuple(str(part) for part in (exc.cmd or cmd)),
            stdout=_as_text(exc.stdout),
            stderr=_as_text(exc.stderr),
            returncode=exc.returncode,
            error=str(exc),
            classification=classification,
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
        console.print(f"[red]{result.error}[/red]")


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
    for _ in range(WAKE_WAIT_SECONDS):
        wait_or_cancel(1, sleep=time.sleep)
        probe = _run_transport_command(
            test_cmd,
            host=host,
            timeout=SSH_PROBE_TIMEOUT_SECONDS,
            mutating=False,
        )
        if probe.ok:
            if verbose:
                console.print(f"[green]SSH connection to {host} restored[/green]")
            return True
    if verbose:
        console.print(
            f"[red]SSH connection to {host} not restored after {wake_label}[/red]"
        )
    return False


def _http_post_termux_trigger(host: str, metadata: dict, verbose: bool) -> bool:
    console = Console()
    ip = metadata.get("ip")
    port = metadata.get("wake_port")
    if not isinstance(ip, str) or not ip or not isinstance(port, int):
        if verbose:
            console.print(
                f"[yellow]No IP/wake port for {host}, skipping HTTP wake trigger[/yellow]"
            )
        return False
    url = f"http://{ip}:{port}"
    request = urllib.request.Request(
        url,
        data=b"wake-ssh",
        method="POST",
        headers={"Content-Type": "text/plain"},
    )
    checkpoint()
    try:
        with urllib.request.urlopen(
            request, timeout=SSH_CONNECT_TIMEOUT_SECONDS
        ) as response:
            response.read()
    except (
        urllib.error.URLError,
        http.client.HTTPException,
        TimeoutError,
        OSError,
    ) as exc:
        if verbose:
            console.print(f"[yellow]Wake POST failed for {host}: {exc}[/yellow]")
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
    if isinstance(ip, str) and ip:
        cmd.extend(["--ip", ip])
    cmd.extend(["--timeout", str(WAKE_WAIT_SECONDS), trigger_command])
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
        if verbose:
            console.print(
                f"[yellow]send_command wake timed out for {host}: {_as_text(exc.stderr) or _as_text(exc.stdout)}[/yellow]"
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
        if verbose:
            console.print(
                f"[yellow]send_command wake exited {result.returncode} for {host}[/yellow]"
            )
        return False
    return _wait_for_ssh(host, metadata, verbose, "send_command wake")


def termux_trigger(host, verbose=False):
    """Attempt to wake up a Termux host using its configured wake method."""
    console = Console()
    metadata = get_host_metadata(host)
    method = _wake_method(host)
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
    data = hosts_config or _load_hosts_config()
    metadata = data.get(host, {})
    if metadata and not isinstance(metadata, dict):
        raise ValueError(f"Host metadata for {host} must be a mapping")
    return metadata or {}


def _remote_dotfiles_path(metadata: dict[str, object]) -> str:
    if is_chroot_host(metadata):
        chroot_path = str(
            metadata.get("chroot_path") or "/data/local/tmp/chrootubuntu/home/mike"
        ).rstrip("/")
        return f"{chroot_path}/.dotfiles"
    home = metadata.get("home")
    if isinstance(home, str) and home.strip():
        return f"{home.rstrip('/')}/.dotfiles"
    return "~/.dotfiles"


def rsync_sync_result(host, dry_run=False, verbose=False) -> TransportResult:
    """Sync dotfiles to a remote host using rsync over SSH and capture diagnostics."""
    console = Console()
    metadata = get_host_metadata(host)
    ssh_target = _ssh_host_for(metadata)
    if not ssh_target:
        message = f"Error: No SSH target defined for {host} in hosts.yaml"
        console.print(f"[red]{message}[/red]")
        return TransportResult(
            False, str(host), (), error=message, classification="config"
        )

    remote_path = f"{ssh_target}:{_remote_dotfiles_path(metadata)}"
    ssh_parts = ["ssh", *_ssh_options(metadata)]
    port = metadata.get("port")
    if isinstance(port, int):
        ssh_parts.extend(["-p", str(port)])
    cmd = ["rsync", "-avz", "-e", shlex.join(ssh_parts)]
    if is_termux_host(host):
        cmd.extend(["--no-owner", "--no-group"])
    if dry_run:
        cmd.append("--dry-run")
    if verbose or dry_run:
        cmd.append("--verbose")
    cmd.extend(["--", str(runtime_path("dotfiles", DOTFILES_DIR)) + "/", remote_path])

    if verbose or dry_run:
        console.print(f"Running: {' '.join(cmd)}")

    result = _run_transport_command(cmd, host=str(host), mutating=not dry_run)
    if result.ok:
        _print_transport_output(
            result,
            success_label=(
                None if dry_run else f"[green]Synced dotfiles to {host}[/green]"
            ),
        )
        return result

    if (
        is_termux_related_host(host)
        and result.classification == "connectivity"
        and not dry_run
    ):
        if verbose:
            console.print(
                f"[yellow]Host {host} appears down, attempting configured wake trigger...[/yellow]"
            )
        if termux_trigger(host, verbose):
            if verbose:
                console.print(f"[green]Host {host} woke up, retrying sync...[/green]")
            retry = _run_transport_command(cmd, host=str(host))
            if retry.ok:
                retry = TransportResult(
                    **{**retry.__dict__, "attempts": 2, "woke": True}
                )
                _print_transport_output(
                    retry, success_label=f"[green]Synced dotfiles to {host}[/green]"
                )
                return retry
            _print_transport_output(retry)
            console.print(f"[red]Error syncing to {host} after trigger[/red]")
            return TransportResult(**{**retry.__dict__, "attempts": 2, "woke": True})
        console.print(f"[red]Failed to wake host {host}[/red]")
        return result

    _print_transport_output(result)
    console.print(f"[red]Error syncing to {host}[/red]")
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

    test_cmd = _ssh_test_cmd(metadata)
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


def rsync_exec_result(host, command, dry_run=False, verbose=False) -> TransportResult:
    """Execute a command on a remote host via SSH and preserve stdout/stderr."""
    console = Console()
    try:
        hosts_config = _load_hosts_config()
        metadata = get_host_metadata(host, hosts_config)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        return TransportResult(
            False, str(host), (), error=str(exc), classification="config"
        )

    ssh_target = _ssh_host_for(metadata)
    if not ssh_target:
        message = f"Error: No SSH target defined for {host} in hosts.yaml"
        console.print(f"[red]{message}[/red]")
        return TransportResult(
            False, str(host), (), error=message, classification="config"
        )

    wrapped_command = _wrap_command_for_host(metadata, str(command))
    cmd = _ssh_command_for(metadata, wrapped_command)
    if not cmd:
        message = f"Error: No SSH target defined for {host} in hosts.yaml"
        console.print(f"[red]{message}[/red]")
        return TransportResult(
            False, str(host), (), error=message, classification="config"
        )

    if verbose or dry_run:
        console.print(f"Running on {host}: {' '.join(cmd)}")

    if dry_run:
        return TransportResult(True, str(host), tuple(cmd), classification="dry-run")

    result = _run_transport_command(cmd, host=str(host))
    if result.ok:
        _print_transport_output(result)
        if verbose:
            console.print(f"[green]Executed on {host}: {command}[/green]")
        return result

    if (
        is_termux_related_host(host)
        and _uses_wake(host)
        and result.classification == "connectivity"
    ):
        if verbose:
            console.print(
                f"[yellow]Host {host} appears down, attempting configured wake trigger...[/yellow]"
            )
        if termux_trigger(host, verbose):
            if verbose:
                console.print(
                    f"[green]Host {host} woke up, retrying command...[/green]"
                )
            retry = _run_transport_command(cmd, host=str(host))
            retry = TransportResult(**{**retry.__dict__, "attempts": 2, "woke": True})
            if retry.ok:
                _print_transport_output(retry)
                if verbose:
                    console.print(f"[green]Executed on {host}: {command}[/green]")
                return retry
            _print_transport_output(retry)
            console.print(f"[red]Error executing on {host} after trigger[/red]")
            return retry
        console.print(f"[red]Failed to wake host {host}[/red]")
        return result

    _print_transport_output(result)
    console.print(f"[red]Error executing on {host}[/red]")
    return result


def rsync_exec(host, command, dry_run=False, verbose=False):
    return rsync_exec_result(host, command, dry_run=dry_run, verbose=verbose).ok


def select_rsync_targets(
    hosts: list[str], *, current: str, selected: list[str], all_hosts: bool
) -> list[str]:
    """Resolve the complete selection before any remote mutation, for CLI and Web."""
    if not hosts:
        raise ValidationError("No enabled hosts found in hosts.yaml")
    if all_hosts:
        targets = list(dict.fromkeys(host for host in hosts if host != current))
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
    if (
        not dry_run
        and not is_termux_related_host(host)
        and not is_host_online(host, verbose=verbose)
    ):
        return TransportResult(
            False,
            str(host),
            (),
            returncode=None,
            error="Host is offline",
            classification="connectivity",
        )
    return rsync_exec_result(host, command, dry_run=dry_run, verbose=verbose)


def rsync_sync_main(args):
    """Sync requested hosts and preserve partial failures in the result."""
    target_hosts = _requested_rsync_hosts(args, get_hosts())
    declare_plan(("remote", len(target_hosts)))
    successes: list[str] = []
    failures: list[str] = []
    warnings: list[str] = []
    for host in target_hosts:
        checkpoint()
        result = execute_unit(
            "remote",
            lambda host=host: rsync_sync_result(
                host, dry_run=args.dry_run, verbose=args.verbose
            ),
            succeeded=lambda result: result.ok,
        )
        if result.ok:
            successes.append(host)
            if result.diagnostics:
                warnings.append(f"{host}: {result.diagnostics}")
        else:
            failures.append(host)
            if result.diagnostics:
                warnings.append(f"{host}: {result.diagnostics}")
    if failures:
        return OperationResult.failure(
            "Rsync sync completed with failures",
            successes=successes,
            failures=failures,
            warnings=warnings,
        )
    return OperationResult.success(
        "Rsync sync completed", successes=successes, warnings=warnings
    )


def rsync_exec_main(args):
    """Execute a command on requested hosts with a typed partial result."""
    remote_command = getattr(args, "remote_command", None)
    if not isinstance(remote_command, str) or not remote_command.strip():
        raise ValidationError("Specify --command")
    target_hosts = _requested_rsync_hosts(args, get_hosts())
    declare_plan(("remote", len(target_hosts)))
    successes: list[str] = []
    failures: list[str] = []
    warnings: list[str] = []
    for host in target_hosts:
        checkpoint()

        result = execute_unit(
            "remote",
            lambda host=host: selected_rsync_exec_result(
                host, remote_command, dry_run=args.dry_run, verbose=args.verbose
            ),
            succeeded=lambda result: result.ok,
        )
        if result.ok:
            successes.append(host)
            if result.diagnostics:
                warnings.append(f"{host}: {result.diagnostics}")
        else:
            failures.append(
                f"{host}: offline"
                if getattr(result, "error", "") == "Host is offline"
                else host
            )
            if result.diagnostics:
                warnings.append(f"{host}: {result.diagnostics}")
    if failures:
        return OperationResult.failure(
            "Rsync exec completed with failures",
            successes=successes,
            failures=failures,
            warnings=warnings,
        )
    return OperationResult.success(
        "Rsync exec completed", successes=successes, warnings=warnings
    )
