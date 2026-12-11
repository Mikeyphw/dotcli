"""Bounded POSIX child execution for CLI, web and direct service callers.

The supervisor owns the local child, not a remote server or an independently
re-sessioned process. A process-group ID remains pinned by its unreaped leader
until final signalling. Captured protocol output is never silently truncated.
"""

from __future__ import annotations

import codecs
import locale
import math
import os
import selectors
import signal
import subprocess
import time
from pathlib import Path

from .errors import ExternalServiceError

DEFAULT_TIMEOUT = 300.0
DEFAULT_CAPTURE_LIMIT = 16 * 1024 * 1024  # per stream
POLL_INTERVAL = 0.05
STOP_GRACE = 0.5
DESCENDANT_STOP_GRACE = 2.0


class SupervisionError(ExternalServiceError):
    def __init__(self, reason: str, *, recovery_required: bool = False):
        self.reason = reason
        self.recovery_required = recovery_required
        message = reason
        if recovery_required:
            message += " External effects require reconciliation."
        super().__init__(message)


class SupervisionTimeout(subprocess.TimeoutExpired, SupervisionError):
    def __init__(self, args, timeout, *, output, stderr, recovery_required):
        subprocess.TimeoutExpired.__init__(self, args, timeout, output, stderr)
        self.reason = f"Subprocess exceeded its {timeout:g}s execution deadline."
        self.recovery_required = recovery_required

    def __str__(self):
        return self.reason + (
            " External effects require reconciliation."
            if self.recovery_required
            else ""
        )


def _positive(value, name):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"{name} must be finite and positive")


def _signal(child, group, signum):
    try:
        if group:
            # Prove that the leader is still our waitable child, even when
            # it has already exited. Never signal an unbound numeric PGID.
            _exited(child, True)
            os.killpg(child.pid, signum)
        elif child.poll() is None:
            child.send_signal(signum)
    except ProcessLookupError:
        pass


def _exited(child, group):
    if not group:
        return child.poll() is not None
    # Popen.poll()/wait() would release the PID before group signalling.
    return (
        os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
    )


def _group_has_live_descendant(pid):
    """Inspect visible Linux processes. Hidden/detached tasks aren't proof of absence."""
    paths = list(Path("/proc").iterdir())
    for path in paths:
        if not path.name.isdecimal() or int(path.name) == pid:
            continue
        try:
            fields = (path / "stat").read_text().rsplit(")", 1)[1].split()
            if (
                fields[0] not in {"Z", "X"}
                and int(fields[2]) == pid
                and int(fields[3]) == pid
            ):
                return True
        except (OSError, ValueError, IndexError):
            continue
    return False


def _close_pipes(child):
    for stream in (child.stdin, child.stdout, child.stderr):
        if stream is not None:
            stream.close()


def _stop(child, group):
    """Retain ownership until reaping; flag unverifiable descendant cleanup."""
    issue = None
    try:
        for signum in (signal.SIGTERM, signal.SIGKILL):
            try:
                _signal(child, group, signum)
            except ChildProcessError:
                issue = "Subprocess leader ownership was lost; group signals refused."
                break
            except PermissionError:
                issue = "Subprocess group signalling was denied."
                if group:
                    # The group might contain a privileged process while the
                    # direct child remains ours. Do not use poll()/reap here.
                    try:
                        if not _exited(child, True):
                            os.kill(child.pid, signum)
                    except (PermissionError, ProcessLookupError, ChildProcessError):
                        pass
            if signum == signal.SIGTERM:
                time.sleep(STOP_GRACE)
        if group and issue is None:
            until = time.monotonic() + DESCENDANT_STOP_GRACE
            while _group_has_live_descendant(child.pid):
                if time.monotonic() >= until:
                    issue = "Visible descendants remain after forced termination."
                    break
                time.sleep(POLL_INTERVAL)
    except OSError:
        issue = "Subprocess termination could not be verified."
    finally:
        # Do not block on inherited pipe descriptors. An unsignalable direct
        # child may still outlast the deadline; keep admission until reaping.
        try:
            _close_pipes(child)
        finally:
            child.wait()
    return issue


def supervise(
    args,
    *,
    token,
    mutating,
    interactive,
    timeout,
    capture_limit,
    check=False,
    capture_output=False,
    input=None,
    **kwargs,
):
    if os.name != "posix":
        raise SupervisionError(
            "POSIX subprocess supervision is unavailable on this platform."
        )
    if timeout is None and not interactive:
        timeout = DEFAULT_TIMEOUT
    if timeout is not None:
        _positive(timeout, "timeout")
    if (
        not isinstance(capture_limit, int)
        or isinstance(capture_limit, bool)
        or capture_limit <= 0
    ):
        raise ValueError("capture_limit must be a positive integer")
    if capture_output:
        if "stdout" in kwargs or "stderr" in kwargs:
            raise ValueError("capture_output cannot be combined with stdout/stderr")
        kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if input is not None:
        if "stdin" in kwargs:
            raise ValueError("input cannot be combined with stdin")
        kwargs["stdin"] = subprocess.PIPE
    text = kwargs.pop("text", None)
    universal = kwargs.pop("universal_newlines", None)
    encoding = kwargs.pop("encoding", None)
    errors = kwargs.pop("errors", None)
    if text is not None and universal is not None and bool(text) != bool(universal):
        raise ValueError("text and universal_newlines disagree")
    text_mode = bool(text or universal or encoding or errors)
    encoding = encoding or locale.getpreferredencoding(False)
    errors = errors or "strict"
    if text_mode:
        codecs.lookup(encoding)
        codecs.lookup_error(errors)
    if input is not None:
        if text_mode:
            if not isinstance(input, str):
                raise TypeError("text input must be str")
            input = input.encode(encoding, errors)
        elif not isinstance(input, (bytes, bytearray, memoryview)):
            raise TypeError("binary input must be bytes-like")
    data = memoryview(input if input is not None else b"").cast("B")
    group = not interactive
    if group and not all(
        hasattr(os, name)
        for name in ("waitid", "P_PID", "WNOWAIT", "WEXITED", "WNOHANG")
    ):
        raise SupervisionError(
            "Owned process-group supervision requires waitid(WNOWAIT)."
        )
    if group and (
        not Path("/proc/self/stat").is_file()
        or signal.getsignal(signal.SIGCHLD) != signal.SIG_DFL
    ):
        raise SupervisionError(
            "Owned process groups require Linux procfs and default SIGCHLD ownership."
        )
    # Callers cannot escape the ownership model using Popen group options.
    if any(
        name in kwargs for name in ("start_new_session", "process_group", "preexec_fn")
    ):
        raise ValueError("Process ownership options are managed by DotCLI")
    kwargs["start_new_session"] = group
    kwargs["bufsize"] = 0
    deadline = None if timeout is None else time.monotonic() + timeout
    from .runtime_context import current_runtime, runtime_child_environment

    if current_runtime() is not None:
        kwargs["env"] = runtime_child_environment(kwargs.get("env"))
    child = subprocess.Popen(args, **kwargs)
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    present = {name: getattr(child, name) is not None for name in buffers}
    uncertain = mutating or not group
    stopped = False
    reaped = False
    try:
        with selectors.DefaultSelector() as sel:
            for name in buffers:
                stream = getattr(child, name)
                if stream is not None:
                    os.set_blocking(stream.fileno(), False)
                    sel.register(stream, selectors.EVENT_READ, name)
            if child.stdin is not None:
                if data:
                    os.set_blocking(child.stdin.fileno(), False)
                    sel.register(child.stdin, selectors.EVENT_WRITE, "stdin")
                else:
                    child.stdin.close()
            while True:
                if token is not None and token.is_requested():
                    raise token.stop(uncertain=uncertain)
                if deadline is not None and time.monotonic() >= deadline:
                    raise SupervisionTimeout(
                        args,
                        timeout,
                        output=bytes(buffers["stdout"]) if present["stdout"] else None,
                        stderr=bytes(buffers["stderr"]) if present["stderr"] else None,
                        recovery_required=uncertain,
                    )
                interval = (
                    POLL_INTERVAL
                    if deadline is None
                    else min(POLL_INTERVAL, max(0, deadline - time.monotonic()))
                )
                events = sel.select(interval)
                for key, _ in events:
                    stream, name = key.fileobj, key.data
                    try:
                        if name == "stdin":
                            count = os.write(stream.fileno(), data[:65536])
                            data = data[count:]
                            if data:
                                continue
                        else:
                            chunk = os.read(stream.fileno(), 65536)
                            if chunk:
                                target = buffers[name]
                                if len(target) + len(chunk) > capture_limit:
                                    raise SupervisionError(
                                        f"Subprocess {name} exceeded the capture limit ({capture_limit} bytes).",
                                        recovery_required=uncertain,
                                    )
                                target.extend(chunk)
                                continue
                    except BlockingIOError:
                        continue
                    except BrokenPipeError:
                        if name != "stdin":
                            raise
                    sel.unregister(stream)
                    stream.close()
                if _exited(child, group):
                    if group and _group_has_live_descendant(child.pid):
                        raise SupervisionError(
                            "Subprocess leader exited with an active descendant.",
                            recovery_required=uncertain,
                        )
                    # Drain any finite buffered output after leader exit. A
                    # hidden process holding pipes cannot extend the deadline.
                    if not sel.get_map():
                        if group:
                            # Final signal while the leader is still unreaped;
                            # includes same-session members invisible in /proc.
                            _signal(child, True, signal.SIGKILL)
                        child.wait()
                        reaped = True
                        break
        if child.returncode != 0 and token is not None and token.is_requested():
            raise token.stop(uncertain=uncertain)
        if child.returncode < 0:
            raise SupervisionError(
                f"Subprocess was terminated by signal {-child.returncode}.",
                recovery_required=uncertain,
            )

        def output(name):
            if not present[name]:
                return None
            raw = bytes(buffers[name])
            if not text_mode:
                return raw
            return (
                raw.decode(encoding, errors).replace("\r\n", "\n").replace("\r", "\n")
            )

        result = subprocess.CompletedProcess(
            args, child.returncode, output("stdout"), output("stderr")
        )
        if check:
            result.check_returncode()
        return result
    except BaseException as exc:
        if not reaped:
            stopped = True
            issue = _stop(child, group)
            if issue:
                raise SupervisionError(issue, recovery_required=True) from exc
        if isinstance(exc, (OSError, UnicodeError, ChildProcessError)):
            raise SupervisionError(
                "Subprocess supervision or output decoding failed.",
                recovery_required=uncertain,
            ) from exc
        raise
    finally:
        if not stopped:
            _close_pipes(child)
