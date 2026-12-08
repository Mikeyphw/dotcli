from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from dotcli.config_io import atomic_write_text
from dotcli.errors import ValidationError
from dotcli.host_resolution import get_host
from dotcli.paths import HOME_DIR
from dotcli.services import rsync as rsync_service
from dotcli.web.state import (
    ActionResultEntry,
    ActionResultState,
    OperationsPageState,
    run_operation_action_with_stream,
)


def _utc_now_iso_from_ts(value: float | None = None) -> str:
    ts = time.time() if value is None else float(value)
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def format_duration(duration_seconds: float | None) -> str:
    if duration_seconds is None:
        return "—"
    if duration_seconds < 1:
        return f"{duration_seconds:.3f}s"
    if duration_seconds < 60:
        return f"{duration_seconds:.1f}s"
    total_seconds = int(duration_seconds)
    minutes, seconds = divmod(total_seconds, 60)
    if minutes < 60:
        return f"{minutes}m {seconds}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m {seconds}s"


SECRET_PATTERNS = (
    re.compile(r"(?i)(password|passwd|token|secret|api[_-]?key)(\s*[=:]\s*)([^\s&;]+)"),
    re.compile(r"(?i)(bearer\s+)([a-z0-9._~+/=-]{8,})"),
)
MAX_JOB_LINES = 400
MAX_LINE_CHARS = 4_000
MAX_HISTORY_BYTES = 512 * 1024
MUTATING_ACTIONS = {"git-pull", "git-push", "git-resolve", "rsync-sync", "rsync-exec"}


def redact_sensitive_text(value: object) -> str:
    text = str(value)
    for pattern in SECRET_PATTERNS:
        if pattern.pattern.lower().startswith("(?i)(bearer"):
            text = pattern.sub(r"\1[redacted]", text)
        else:
            text = pattern.sub(r"\1\2[redacted]", text)
    return text


def _bounded_line(value: object) -> str:
    rendered = redact_sensitive_text(value)
    if len(rendered) > MAX_LINE_CHARS:
        return rendered[:MAX_LINE_CHARS] + "…[truncated]"
    return rendered


@dataclass
class OperationStreamJob:
    job_id: str
    action: str
    scope: str
    dry_run: bool
    selected_hosts: list[str]
    status: str = "running"
    summary: str = "Starting operation..."
    lines: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    completed_at: float | None = None
    result_state: OperationsPageState | None = None
    cancel_requested: bool = False
    worker_started: bool = False

    @property
    def started_at(self) -> str:
        return _utc_now_iso_from_ts(self.created_at)

    @property
    def finished_at(self) -> str | None:
        return (
            _utc_now_iso_from_ts(self.completed_at)
            if self.completed_at is not None
            else None
        )

    @property
    def duration_seconds(self) -> float | None:
        if self.completed_at is None:
            return None
        return max(0.0, round(self.completed_at - self.created_at, 3))

    @property
    def mode(self) -> str:
        return "dry-run" if self.dry_run else "live"

    @property
    def target_count(self) -> int:
        return len(self.selected_hosts)

    def append_line(self, line: str) -> None:
        rendered = _bounded_line(line)
        if rendered:
            self.lines.append(rendered)
            if len(self.lines) > MAX_JOB_LINES:
                overflow = len(self.lines) - MAX_JOB_LINES
                del self.lines[:overflow]

    def snapshot(self) -> dict[str, object]:
        result = self.result_state.result if self.result_state else None
        return {
            "job_id": self.job_id,
            "action": self.action,
            "scope": self.scope,
            "dry_run": self.dry_run,
            "mode": self.mode,
            "selected_hosts": list(self.selected_hosts),
            "target_count": self.target_count,
            "status": self.status,
            "summary": redact_sensitive_text(self.summary),
            "lines": [_bounded_line(line) for line in self.lines],
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_seconds": self.duration_seconds,
            "duration_text": format_duration(self.duration_seconds),
            "cancel_requested": self.cancel_requested,
            "result": (
                {
                    "ok": bool(result.ok) if result else None,
                    "summary": result.summary if result else None,
                    "entries": [
                        {
                            "target": entry.target,
                            "ok": entry.ok,
                            "output": redact_sensitive_text(entry.output),
                        }
                        for entry in (result.entries if result else [])
                    ],
                }
                if result
                else None
            ),
        }


OPERATIONS_HISTORY_PATH = (
    HOME_DIR / ".config" / "dotcli" / "web" / "operations-history.json"
)
MAX_PERSISTED_JOBS = 100
HISTORY_SCHEMA_VERSION = 2


def _ensure_history_parent() -> None:
    OPERATIONS_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)


class OperationStreamManager:
    def __init__(self) -> None:
        self._jobs: dict[str, OperationStreamJob] = {}
        self._events: dict[str, deque[tuple[int, str]]] = {}
        self._next_event_id: dict[str, int] = {}
        self._conditions: dict[str, threading.Condition] = {}
        self._lock = threading.Lock()
        self._history_lock = threading.Lock()
        self.history_diagnostics: list[str] = []
        self._load_history()

    @staticmethod
    def _is_mutating(action: str) -> bool:
        return str(action or "").strip().lower() in MUTATING_ACTIONS

    def _has_running_mutation_locked(self) -> OperationStreamJob | None:
        for job in self._jobs.values():
            if (
                job.completed_at is None
                and job.status in {"running", "queued", "starting", "cancel-requested"}
                and self._is_mutating(job.action)
                and not job.dry_run
            ):
                return job
        return None

    def _enforce_history_bounds_locked(self) -> None:
        jobs = sorted(
            self._jobs.values(),
            key=lambda job: (job.completed_at or job.created_at),
            reverse=True,
        )
        active = [job for job in jobs if job.completed_at is None]
        finished = [job for job in jobs if job.completed_at is not None]
        keep_ids = {job.job_id for job in active + finished[:max(0, MAX_PERSISTED_JOBS - len(active))]}
        for job_id in list(self._jobs):
            if job_id not in keep_ids:
                self._jobs.pop(job_id, None)
                self._events.pop(job_id, None)
                self._next_event_id.pop(job_id, None)
                self._conditions.pop(job_id, None)
        # Bound persisted line volume. Keep newest tail lines first because older
        # lines are already visible in the terminal/event stream during a run.
        while True:
            payload = json.dumps(self._history_payload_unbounded(), indent=2)
            if len(payload.encode("utf-8")) <= MAX_HISTORY_BYTES:
                break
            reduced = False
            for job in reversed(jobs[:MAX_PERSISTED_JOBS]):
                if len(job.lines) > 20:
                    del job.lines[: max(1, len(job.lines) // 4)]
                    reduced = True
                    break
            if not reduced:
                break

    def _history_payload_unbounded(self) -> dict[str, object]:
        jobs = sorted(
            self._jobs.values(),
            key=lambda job: (job.completed_at or job.created_at),
            reverse=True,
        )[:MAX_PERSISTED_JOBS]
        return {
            "schema_version": HISTORY_SCHEMA_VERSION,
            "jobs": [job.snapshot() for job in jobs],
        }

    def _history_payload(self) -> dict[str, object]:
        return self._history_payload_unbounded()

    def _persist_history(self) -> None:
        try:
            with self._history_lock:
                _ensure_history_parent()
                with self._lock:
                    self._enforce_history_bounds_locked()
                    payload = self._history_payload_unbounded()
                rendered = json.dumps(payload, indent=2) + "\n"
                atomic_write_text(OPERATIONS_HISTORY_PATH, rendered)
        except Exception as exc:
            message = f"Operation history could not be saved atomically: {exc}"
            if message not in self.history_diagnostics:
                self.history_diagnostics.append(message)

    def _backup_corrupt_history(self, exc: Exception) -> None:
        if not OPERATIONS_HISTORY_PATH.exists():
            return
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%S")
        backup = OPERATIONS_HISTORY_PATH.with_name(
            f"{OPERATIONS_HISTORY_PATH.name}.corrupt-{stamp}-{uuid.uuid4().hex[:8]}"
        )
        try:
            os.replace(OPERATIONS_HISTORY_PATH, backup)
            self.history_diagnostics.append(
                f"Corrupt operation history was preserved at {backup}: {exc}"
            )
        except Exception as backup_exc:
            self.history_diagnostics.append(
                "Operation history is corrupt and could not be backed up: "
                f"{exc}; backup failed: {backup_exc}"
            )

    def _result_state_from_snapshot(
        self, job: OperationStreamJob, item: dict[str, object]
    ) -> OperationsPageState | None:
        raw = item.get("result")
        if not isinstance(raw, dict):
            return None
        entries = [
            ActionResultEntry(
                target=str(entry.get("target") or ""),
                ok=bool(entry.get("ok", False)),
                output=str(entry.get("output") or ""),
            )
            for entry in raw.get("entries", [])
            if isinstance(entry, dict)
        ]
        result = ActionResultState(
            action=job.action,
            scope=job.scope,
            ok=bool(raw.get("ok", False)),
            dry_run=job.dry_run,
            entries=entries,
            selected_hosts=list(job.selected_hosts),
            summary=str(raw.get("summary") or job.summary),
        )
        return OperationsPageState(
            current_host=(job.selected_hosts[0] if job.selected_hosts else "local"),
            hosts=[],
            git_available=False,
            rsync_available=False,
            selected_hosts=list(job.selected_hosts),
            result=result,
            diagnostics=[],
        )

    def _load_history(self) -> None:
        if not OPERATIONS_HISTORY_PATH.exists():
            return
        try:
            payload = json.loads(OPERATIONS_HISTORY_PATH.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("history root must be an object")
            version = int(payload.get("schema_version", 1))
            if version not in {1, HISTORY_SCHEMA_VERSION}:
                raise ValueError(f"unsupported history schema version {version}")
            raw_jobs = payload.get("jobs", [])
            if not isinstance(raw_jobs, list):
                raise ValueError("history jobs must be a list")

            converted_running = False
            for item in raw_jobs:
                if not isinstance(item, dict):
                    raise ValueError("history job entries must be objects")
                status = str(item.get("status") or "completed")
                completed_at = (
                    float(item.get("completed_at"))
                    if item.get("completed_at") is not None
                    else None
                )
                summary = str(item.get("summary") or "")
                if status in {"running", "queued", "starting", "cancel-requested"} and completed_at is None:
                    status = "interrupted"
                    completed_at = time.time()
                    summary = summary or "Operation interrupted by server restart."
                    if "restart" not in summary.lower():
                        summary = f"{summary} (interrupted by server restart)"
                    converted_running = True
                job = OperationStreamJob(
                    job_id=str(item.get("job_id") or uuid.uuid4().hex),
                    action=str(item.get("action") or ""),
                    scope=str(item.get("scope") or ""),
                    dry_run=bool(item.get("dry_run", True)),
                    selected_hosts=[
                        str(value) for value in item.get("selected_hosts", [])
                    ],
                    status=status,
                    summary=summary,
                    lines=[_bounded_line(line) for line in item.get("lines", [])],
                    created_at=float(item.get("created_at") or time.time()),
                    completed_at=completed_at,
                )
                job.result_state = self._result_state_from_snapshot(job, item)
                self._jobs[job.job_id] = job
                self._events[job.job_id] = deque()
                self._next_event_id[job.job_id] = 1
                self._conditions[job.job_id] = threading.Condition()
            if version == 1 or converted_running:
                self._persist_history()
        except Exception as exc:
            self._jobs.clear()
            self._events.clear()
            self._next_event_id.clear()
            self._conditions.clear()
            self._backup_corrupt_history(exc)

    def recent_jobs(self, *, limit: int = 10) -> list[dict[str, object]]:
        with self._lock:
            jobs = sorted(
                self._jobs.values(),
                key=lambda job: (job.completed_at or job.created_at),
                reverse=True,
            )
            return [job.snapshot() for job in jobs[:limit]]

    def get_job(self, job_id: str) -> OperationStreamJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def cancel_job(self, job_id: str) -> OperationStreamJob | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job.completed_at is None:
                job.cancel_requested = True
                job.status = "cancel-requested"
                job.summary = (
                    "Cancellation requested; the active worker must finish safely."
                    if job.worker_started else "Cancellation requested before execution."
                )
                condition = self._conditions.get(job_id)
                if condition:
                    with condition:
                        self._append_event_locked(
                            job_id,
                            json.dumps({"type": "cancel-requested", "snapshot": job.snapshot()}),
                        )
                        condition.notify_all()
        self._persist_history()
        return job

    def start_job(
        self,
        *,
        action: str,
        scope: str,
        dry_run: bool,
        selected_hosts: list[str],
        runner: Callable[[Callable[[str], None]], OperationsPageState],
    ) -> OperationStreamJob:
        job = OperationStreamJob(
            job_id=uuid.uuid4().hex,
            action=action,
            scope=scope,
            dry_run=dry_run,
            selected_hosts=list(selected_hosts),
        )
        with self._lock:
            if self._is_mutating(action) and not dry_run:
                running = self._has_running_mutation_locked()
                if running is not None:
                    raise ValidationError(
                        "Another live mutating operation is already running: "
                        f"{running.job_id}. Wait for it to finish or cancel it before starting a new live mutation."
                    )
            self._jobs[job.job_id] = job
            self._events[job.job_id] = deque()
            self._next_event_id[job.job_id] = 1
            self._conditions[job.job_id] = threading.Condition()
        self._persist_history()

        def emit(line: str) -> None:
            rendered = _bounded_line(line)
            if rendered == "":
                return
            payload = json.dumps({"type": "line", "line": rendered})
            with self._conditions[job.job_id]:
                job.append_line(rendered)
                self._append_event_locked(job.job_id, payload)
                self._conditions[job.job_id].notify_all()
            self._persist_history()

        def run() -> None:
            event_payload: str | None = None
            try:
                with self._lock:
                    cancelled_before_start = job.cancel_requested
                    if not cancelled_before_start:
                        job.worker_started = True
                if cancelled_before_start:
                    with self._lock:
                        job.status = "cancelled"
                        job.summary = "Cancelled before execution; no worker ran."
                        job.completed_at = time.time()
                    event_payload = json.dumps({"type": "done", "snapshot": job.snapshot()})
                    return
                state = runner(emit)
                job.result_state = state
                if state.result:
                    sanitized_entries = [
                        ActionResultEntry(
                            target=entry.target,
                            ok=entry.ok,
                            output=redact_sensitive_text(entry.output),
                        )
                        for entry in state.result.entries
                    ]
                    state = OperationsPageState(
                        current_host=state.current_host,
                        hosts=state.hosts,
                        git_available=state.git_available,
                        rsync_available=state.rsync_available,
                        selected_hosts=state.selected_hosts,
                        diagnostics=state.diagnostics,
                        error_state=state.error_state,
                        recent_jobs=state.recent_jobs,
                        result=ActionResultState(
                            action=state.result.action,
                            scope=state.result.scope,
                            ok=state.result.ok,
                            dry_run=state.result.dry_run,
                            entries=sanitized_entries,
                            selected_hosts=state.result.selected_hosts,
                            summary=redact_sensitive_text(state.result.summary),
                        ),
                    )
                    job.result_state = state
                    job.summary = state.result.summary
                    job.scope = state.result.scope
                    job.action = state.result.action
                    if state.result.selected_hosts:
                        job.selected_hosts = list(state.result.selected_hosts)
                    status = "success" if state.result.ok else "error"
                else:
                    status = "success"
                    job.summary = "Operation finished."
                with self._lock:
                    if job.cancel_requested:
                        job.summary += " Cancellation was requested, but the active operation ran to completion."
                    job.status = status
                    job.completed_at = time.time()
                event_payload = json.dumps({"type": "done", "snapshot": job.snapshot()})
            except Exception as exc:  # pragma: no cover
                with self._lock:
                    job.status = "error"
                    job.summary = redact_sensitive_text(exc)
                    job.append_line(job.summary)
                    job.completed_at = time.time()
                event_payload = json.dumps(
                    {"type": "error", "line": job.summary, "snapshot": job.snapshot()}
                )
            finally:
                self._persist_history()
                if event_payload is not None:
                    self._push_event(job.job_id, event_payload)
                with self._conditions[job.job_id]:
                    self._conditions[job.job_id].notify_all()

        threading.Thread(target=run, daemon=True).start()
        return job

    def _append_event_locked(self, job_id: str, payload: str) -> int:
        event_id = self._next_event_id[job_id]
        self._next_event_id[job_id] = event_id + 1
        self._events[job_id].append((event_id, payload))
        return event_id

    def _push_event(self, job_id: str, payload: str) -> int:
        with self._conditions[job_id]:
            event_id = self._append_event_locked(job_id, payload)
            self._conditions[job_id].notify_all()
            return event_id

    def event_stream(self, job_id: str, *, after_event_id: int | None = None):
        if job_id not in self._jobs:
            return
        condition = self._conditions[job_id]
        with condition:
            latest_event_id = self._next_event_id[job_id] - 1
            snapshot = self._jobs[job_id].snapshot()
            snapshot["event_cursor"] = latest_event_id
            # A snapshot is canonical and already contains every line emitted up to
            # latest_event_id, so streaming begins strictly after that cursor.
            cursor = latest_event_id
            if after_event_id is not None:
                cursor = max(cursor, int(after_event_id))
        yield (
            f"id: {latest_event_id}\n"
            f"event: snapshot\ndata: {json.dumps(snapshot)}\n\n"
        )
        while True:
            with condition:
                pending = [
                    (event_id, payload)
                    for event_id, payload in self._events[job_id]
                    if event_id > cursor
                ]
                if not pending and self._jobs[job_id].completed_at is None:
                    condition.wait(timeout=5.0)
                    pending = [
                        (event_id, payload)
                        for event_id, payload in self._events[job_id]
                        if event_id > cursor
                    ]
                completed = self._jobs[job_id].completed_at is not None
            for event_id, payload in pending:
                cursor = event_id
                yield (
                    f"id: {event_id}\n"
                    f"event: message\ndata: {payload}\n\n"
                )
            if completed:
                break
        end_id = self._push_event(job_id, json.dumps({"type": "end"}))
        yield f"id: {end_id}\n" + 'event: end\ndata: {"type": "end"}\n\n'


stream_manager = OperationStreamManager()


def start_streamed_operation(
    action: str,
    *,
    host: str | None = None,
    hosts: list[str] | None = None,
    all_hosts: bool = False,
    command: str | None = None,
    dry_run: bool = True,
    verbose: bool = False,
):
    normalized_action = str(action or "").strip().lower()
    if normalized_action.startswith("git-"):
        selected_hosts = ["local"]
    elif all_hosts:
        try:
            selected_hosts = sorted(str(value) for value in rsync_service.get_hosts())
        except Exception:
            selected_hosts = []
    elif hosts:
        selected_hosts = [str(value) for value in hosts if str(value)]
    elif host:
        selected_hosts = [str(host)]
    else:
        selected_hosts = [get_host()]
    selected_scope = (
        ", ".join(selected_hosts) if selected_hosts else "no targets"
    )

    return stream_manager.start_job(
        action=action,
        scope=selected_scope,
        dry_run=dry_run,
        selected_hosts=selected_hosts,
        runner=lambda emit: run_operation_action_with_stream(
            action,
            host=host,
            hosts=hosts,
            all_hosts=all_hosts,
            command=command,
            dry_run=dry_run,
            verbose=verbose,
            emit=emit,
        ),
    )
