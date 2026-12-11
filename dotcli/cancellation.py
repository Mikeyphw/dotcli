"""Cooperative cancellation and the minimal owned-child stop boundary.

A cancellation request is not a terminal result.  Local journals finish their
rollback before the caller sees cancellation; interrupted external mutations
have uncertain effects and require reconciliation, not automatic replay.
"""

from __future__ import annotations

import signal
import sys
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable

from .subprocess_supervision import DEFAULT_CAPTURE_LIMIT, SupervisionError, supervise


class OperationCancelled(KeyboardInterrupt):
    def __init__(
        self, *, recovery_required: bool = False, completed: tuple[str, ...] = ()
    ):
        self.recovery_required = recovery_required
        self.completed = completed
        message = (
            "Stopped local execution; external effects require reconciliation."
            if recovery_required
            else "Cancelled at a safe execution boundary."
        )
        if completed:
            message += " Completed steps remain: " + ", ".join(completed) + "."
        super().__init__(message)


class CancellationToken:
    def __init__(
        self, on_stopping: Callable[[], None] | None = None, *, interactive=False
    ):
        self.requested = threading.Event()
        self.signal_requested = False
        self.on_stopping = on_stopping
        self.interactive = interactive
        self.completed: list[str] = []
        self.uncertain = False
        self.batch_reconciliation_required = False
        self.supervision_failure: SupervisionError | None = None
        self.external_request: Callable[[], bool] | None = None

    def request(self) -> None:
        self.requested.set()

    def is_requested(self) -> bool:
        return (
            self.signal_requested
            or self.requested.is_set()
            or bool(self.external_request and self.external_request())
        )

    def stop(self, *, uncertain: bool = False) -> OperationCancelled:
        self.uncertain |= uncertain
        if self.on_stopping is not None:
            self.on_stopping()
        return OperationCancelled(
            recovery_required=self.uncertain, completed=tuple(self.completed)
        )


_current: ContextVar[CancellationToken | None] = ContextVar(
    "dotcli_cancellation", default=None
)
_deferred: ContextVar[int] = ContextVar("dotcli_deferred_signals", default=0)
_cleanup: ContextVar[int] = ContextVar("dotcli_cancellation_cleanup", default=0)


@contextmanager
def cancellation_scope(token: CancellationToken):
    marker = _current.set(token)
    try:
        yield token
    finally:
        _current.reset(marker)


@contextmanager
def external_cancellation_scope(check: Callable[[], bool]):
    token = _current.get()
    previous = token.external_request if token else None
    if token is not None:
        token.external_request = check
    try:
        yield
    finally:
        if token is not None:
            token.external_request = previous


@contextmanager
def ensure_cancellation_scope():
    """Give direct coordinator callers the same sticky failure boundary."""
    token = _current.get()
    if token is not None:
        yield token
    else:
        with cancellation_scope(CancellationToken()) as token:
            yield token


@contextmanager
def defer_signals():
    marker = _deferred.set(_deferred.get() + 1)
    try:
        yield
    finally:
        _deferred.reset(marker)


@contextmanager
def cleanup_scope():
    """Journal rollback and terminal reporting must not cancel themselves."""
    marker = _cleanup.set(_cleanup.get() + 1)
    try:
        with defer_signals():
            yield
    finally:
        _cleanup.reset(marker)


def checkpoint() -> None:
    token = _current.get()
    if token is not None and not _cleanup.get():
        if token.supervision_failure is not None:
            raise token.supervision_failure
        if token.is_requested():
            raise token.stop()


def mark_uncertain() -> None:
    token = _current.get()
    if token is not None:
        token.uncertain = True


def has_uncertain_effects() -> bool:
    token = _current.get()
    return bool(token is not None and token.uncertain)


def require_batch_reconciliation() -> None:
    """Persist the distinction between uncertain terminal effects and a live step.

    Some native Git recovery routines mark an in-progress step uncertain for
    cancellation but later verify completion. A failed batch must instead
    retain its admission reservation until the owner reconciles it.
    """
    token = _current.get()
    if token is not None:
        token.uncertain = True
        token.batch_reconciliation_required = True


def batch_reconciliation_required() -> bool:
    token = _current.get()
    return bool(token is not None and token.batch_reconciliation_required)


def note_completed(label: str) -> None:
    token = _current.get()
    if token is not None:
        token.completed.append(label)


def wait_or_cancel(
    seconds: float, *, sleep: Callable[[float], None] = time.sleep
) -> None:
    token = _current.get()
    if token is None or _cleanup.get():
        sleep(seconds)
    else:
        deadline = time.monotonic() + seconds
        while True:
            checkpoint()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            token.requested.wait(min(remaining, 0.1))


@contextmanager
def cli_cancellation():
    """Preserve interactive signal handling outside protected boundaries."""
    token = CancellationToken(interactive=bool(sys.stdin.isatty()))
    with cancellation_scope(token):
        if threading.current_thread() is not threading.main_thread():
            yield token
            return
        previous = {}

        def request(signum, frame):
            # Signal handlers must not acquire an Event/Condition lock: a
            # signal may arrive while this thread is inside that very lock.
            token.signal_requested = True
            if not _deferred.get():
                # Outside a declared protected boundary, completed effects
                # cannot be inferred from a signal alone.
                raise token.stop(uncertain=True)

        try:
            for signum in (signal.SIGINT, signal.SIGTERM):
                previous[signum] = signal.signal(signum, request)
            yield token
        finally:
            for signum, handler in previous.items():
                signal.signal(signum, handler)


def supervision_failure() -> SupervisionError | None:
    token = _current.get()
    return token.supervision_failure if token is not None else None


def require_supervision_complete() -> None:
    failure = supervision_failure()
    if failure is not None:
        raise failure


def run_cancellable(
    args,
    *,
    mutating: bool = True,
    step: str | None = None,
    check: bool | None = None,
    capture_output: bool | None = None,
    timeout: float | None = None,
    input=None,
    interactive: bool | None = None,
    capture_limit: int = DEFAULT_CAPTURE_LIMIT,
    **kwargs,
):
    """Route every production invocation through the same child supervisor.

    Explicit interactive calls keep the controlling terminal and have no
    implicit time limit. Ordinary mutating CLI calls can retain terminal access
    for credential prompts, but remain bounded by the default deadline.
    Read-only and explicitly batch calls use an owned process group.
    """
    from .subprocess_supervision import DEFAULT_TIMEOUT

    token = _current.get()
    active_token = None if _cleanup.get() else token
    terminal = (
        bool(active_token and active_token.interactive and mutating)
        if interactive is None
        else interactive
    )
    if timeout is None and interactive is not True:
        timeout = DEFAULT_TIMEOUT
    checkpoint()
    with defer_signals():
        checkpoint()
        try:
            result = supervise(
                args,
                token=active_token,
                mutating=mutating,
                interactive=terminal,
                timeout=timeout,
                capture_limit=capture_limit,
                check=check,
                capture_output=capture_output,
                input=input,
                **kwargs,
            )
        except SupervisionError as exc:
            if active_token is not None and exc.recovery_required:
                active_token.uncertain = True
                active_token.supervision_failure = exc
            raise
    if step is not None and result.returncode == 0:
        note_completed(step)
    return result
