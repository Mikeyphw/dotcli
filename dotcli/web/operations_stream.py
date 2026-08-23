from __future__ import annotations

import json
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from dotcli.paths import HOME_DIR
from dotcli.web.state import OperationsPageState, run_operation_action_with_stream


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
        rendered = str(line).rstrip()
        if rendered:
            self.lines.append(rendered)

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
            "summary": self.summary,
            "lines": list(self.lines),
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_seconds": self.duration_seconds,
            "duration_text": format_duration(self.duration_seconds),
            "result": (
                {
                    "ok": bool(result.ok) if result else None,
                    "summary": result.summary if result else None,
                    "entries": [
                        {"target": entry.target, "ok": entry.ok, "output": entry.output}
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


def _ensure_history_parent() -> None:
    OPERATIONS_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)


class OperationStreamManager:
    def __init__(self) -> None:
        self._jobs: dict[str, OperationStreamJob] = {}
        self._events: dict[str, deque[str]] = {}
        self._conditions: dict[str, threading.Condition] = {}
        self._lock = threading.Lock()
        self._load_history()

    def _persist_history(self) -> None:
        try:
            _ensure_history_parent()
            jobs = sorted(
                self._jobs.values(),
                key=lambda job: (job.completed_at or job.created_at),
                reverse=True,
            )[:MAX_PERSISTED_JOBS]
            payload = {"jobs": [job.snapshot() for job in jobs]}
            OPERATIONS_HISTORY_PATH.write_text(
                json.dumps(payload, indent=2), encoding="utf-8"
            )
        except Exception:
            return

    def _load_history(self) -> None:
        try:
            if not OPERATIONS_HISTORY_PATH.exists():
                return
            payload = json.loads(OPERATIONS_HISTORY_PATH.read_text(encoding="utf-8"))
            for item in payload.get("jobs", []):
                job = OperationStreamJob(
                    job_id=str(item.get("job_id") or uuid.uuid4().hex),
                    action=str(item.get("action") or ""),
                    scope=str(item.get("scope") or ""),
                    dry_run=bool(item.get("dry_run", True)),
                    selected_hosts=[
                        str(value) for value in item.get("selected_hosts", [])
                    ],
                    status=str(item.get("status") or "completed"),
                    summary=str(item.get("summary") or ""),
                    lines=[str(line) for line in item.get("lines", [])],
                    created_at=float(item.get("created_at") or time.time()),
                    completed_at=(
                        float(item.get("completed_at"))
                        if item.get("completed_at") is not None
                        else None
                    ),
                )
                self._jobs[job.job_id] = job
                self._events[job.job_id] = deque()
                self._conditions[job.job_id] = threading.Condition()
        except Exception:
            return

    def recent_jobs(self, *, limit: int = 10) -> list[dict[str, object]]:
        with self._lock:
            jobs = sorted(
                self._jobs.values(),
                key=lambda job: (job.completed_at or job.created_at),
                reverse=True,
            )
            return [job.snapshot() for job in jobs[:limit]]

    def get_job(self, job_id: str) -> OperationStreamJob | None:
        return self._jobs.get(job_id)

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
            self._jobs[job.job_id] = job
            self._events[job.job_id] = deque()
            self._conditions[job.job_id] = threading.Condition()
        self._persist_history()

        def emit(line: str) -> None:
            job.append_line(line)
            self._persist_history()
            payload = json.dumps({"type": "line", "line": str(line)})
            self._push_event(job.job_id, payload)

        def run() -> None:
            try:
                state = runner(emit)
                job.result_state = state
                if state.result:
                    job.summary = state.result.summary
                    job.scope = state.result.scope
                    job.action = state.result.action
                    status = "success" if state.result.ok else "error"
                else:
                    status = "success"
                    job.summary = "Operation finished."
                job.status = status
                self._persist_history()
                self._push_event(
                    job.job_id, json.dumps({"type": "done", "snapshot": job.snapshot()})
                )
            except Exception as exc:  # pragma: no cover
                job.status = "error"
                job.summary = str(exc)
                job.append_line(str(exc))
                self._persist_history()
                self._push_event(
                    job.job_id,
                    json.dumps(
                        {"type": "error", "line": str(exc), "snapshot": job.snapshot()}
                    ),
                )
            finally:
                job.completed_at = time.time()
                self._persist_history()
                with self._conditions[job.job_id]:
                    self._conditions[job.job_id].notify_all()

        threading.Thread(target=run, daemon=True).start()
        return job

    def _push_event(self, job_id: str, payload: str) -> None:
        with self._conditions[job_id]:
            self._events[job_id].append(payload)
            self._conditions[job_id].notify_all()

    def event_stream(self, job_id: str):
        if job_id not in self._jobs:
            yield 'event: error\ndata: {"type": "error", "line": "Unknown job."}\n\n'
            return
        snapshot = self._jobs[job_id].snapshot()
        yield f"event: snapshot\ndata: {json.dumps(snapshot)}\n\n"
        cursor = 0
        while True:
            with self._conditions[job_id]:
                if (
                    cursor >= len(self._events[job_id])
                    and self._jobs[job_id].completed_at is None
                ):
                    self._conditions[job_id].wait(timeout=5.0)
                while cursor < len(self._events[job_id]):
                    payload = self._events[job_id][cursor]
                    cursor += 1
                    yield f"event: message\ndata: {payload}\n\n"
                if self._jobs[job_id].completed_at is not None:
                    break
        yield 'event: end\ndata: {"type": "end"}\n\n'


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
    selected_hosts = [value for value in (hosts or []) if value]
    selected_scope = (
        "all hosts"
        if all_hosts
        else (", ".join(selected_hosts) if selected_hosts else (host or "current host"))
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
