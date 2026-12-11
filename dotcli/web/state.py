from __future__ import annotations

from dotcli.runtime_context import current_runtime, runtime_home, runtime_path

"""Web-facing view-model loaders for the dotcli web UI."""

import hashlib
import json
import math
import shutil
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from dotcli.cancellation import checkpoint
from dotcli.errors import (
    DotcliError,
    ExternalServiceError,
    NotFoundError,
    OperationReportedFailure,
    PermissionError,
    ValidationError,
    translate_legacy_error,
)
from dotcli.execution_progress import declare_plan, execute_unit
from dotcli.host_resolution import get_host
from dotcli.paths import (
    DOTFILES_DIR,
    config_file,
    hosts_file,
    legacy_config_files,
    legacy_hosts_files,
    tracking_dir,
)
from dotcli.results import operation_exit_code
from dotcli.services import binaries as binaries_service
from dotcli.services import completions as completions_service
from dotcli.services import git as git_service
from dotcli.services import rsync as rsync_service
from dotcli.services import shell_assets as shell_assets_service
from dotcli.services import zsh as zsh_service
from dotcli.services.diagnostics import (
    DiagnosticFinding,
    findings_from_items,
    messages_from_findings,
)
from dotcli.services.hosts import load_hosts_manifest
from dotcli.services.symlinks import (
    apply_symlink_plan,
    load_symlink_config,
    plan_symlinks,
    resolve_target_hosts,
)
from dotcli.subprocess_supervision import SupervisionError
from dotcli.web.errors import (
    build_diagnostics_warning_state,
    build_operation_failure_state,
)
from dotcli.web.security import redact_web_text as _redact_sensitive_text


@dataclass(frozen=True)
class PaginationState:
    page: int
    page_size: int
    total_count: int
    total_pages: int

    @property
    def start_index(self) -> int:
        if self.total_count == 0:
            return 0
        return (self.page - 1) * self.page_size + 1

    @property
    def end_index(self) -> int:
        return min(self.total_count, self.page * self.page_size)


@dataclass(frozen=True)
class RuntimeState:
    current_host: str
    context: str | None = None

    @property
    def label(self) -> str:
        return (
            f"{self.current_host}:{self.context}" if self.context else self.current_host
        )


@dataclass(frozen=True)
class DiagnosticsState:
    messages: list[str] = field(default_factory=list)
    findings: list[DiagnosticFinding] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.messages)

    @property
    def actionable_count(self) -> int:
        if self.findings:
            return sum(
                1 for finding in self.findings if finding.level in {"warning", "error"}
            )
        normalized = [
            message.strip().lower() for message in self.messages if message.strip()
        ]
        neutral_messages = {
            "no issues reported.",
            "no diagnostics reported by shared services.",
            "no binary issues reported.",
            "no completion issues reported.",
            "no tool issues reported.",
            "no zsh startup issues reported.",
            "operations are available through the shared git and rsync services.",
        }
        return sum(1 for message in normalized if message not in neutral_messages)

    @property
    def has_actionable_messages(self) -> bool:
        if self.findings:
            return any(
                finding.level in {"warning", "error"} for finding in self.findings
            )
        normalized = {
            message.strip().lower() for message in self.messages if message.strip()
        }
        neutral_messages = {
            "no issues reported.",
            "no diagnostics reported by shared services.",
            "no binary issues reported.",
            "no completion issues reported.",
            "no tool issues reported.",
            "no zsh startup issues reported.",
            "operations are available through the shared git and rsync services.",
        }
        return any(message not in neutral_messages for message in normalized)


@dataclass(frozen=True)
class InventoryState:
    items: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.items)


@dataclass(frozen=True)
class QueryState:
    search: str = ""
    sort: str = ""
    pagination: PaginationState | None = None

    @property
    def total_count(self) -> int:
        return self.pagination.total_count if self.pagination else 0

    @property
    def visible_count(self) -> int:
        if self.pagination:
            return max(
                0,
                self.pagination.end_index
                - self.pagination.start_index
                + (1 if self.pagination.total_count else 0),
            )
        return 0


@dataclass(frozen=True)
class ActionResultEntry:
    target: str
    ok: bool
    output: str


@dataclass(frozen=True)
class ActionResultState:
    action: str
    scope: str
    ok: bool
    dry_run: bool
    entries: list[ActionResultEntry]
    selected_hosts: list[str]
    summary: str

    @property
    def target_count(self) -> int:
        return len(self.entries)

    @property
    def failure_count(self) -> int:
        return sum(1 for entry in self.entries if not entry.ok)

    @property
    def success_count(self) -> int:
        return sum(1 for entry in self.entries if entry.ok)


def _coerce_positive_int(value: Any, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _paginate_rows(
    rows: list[Any],
    *,
    page: int | None = None,
    page_size: int | None = None,
    default_page_size: int = 25,
) -> tuple[list[Any], PaginationState]:
    effective_size = min(_coerce_positive_int(page_size, default_page_size), 200)
    total_count = len(rows)
    total_pages = max(1, math.ceil(total_count / effective_size)) if total_count else 1
    current_page = min(max(_coerce_positive_int(page, 1), 1), total_pages)
    start = (current_page - 1) * effective_size
    end = start + effective_size
    return rows[start:end], PaginationState(
        page=current_page,
        page_size=effective_size,
        total_count=total_count,
        total_pages=total_pages,
    )


@dataclass(frozen=True)
class DashboardCard:
    title: str
    value: str
    detail: str


@dataclass(frozen=True)
class DashboardPageState:
    current_host: str
    context: str
    cards: list[DashboardCard]
    diagnostics: list[str]
    known_hosts: list[str]

    @property
    def runtime(self) -> RuntimeState:
        return RuntimeState(current_host=self.current_host, context=self.context)

    @property
    def diagnostics_state(self) -> DiagnosticsState:
        return DiagnosticsState(messages=list(self.diagnostics))


@dataclass(frozen=True)
class HostsPageState:
    current_host: str
    rows: list[dict[str, str]]
    known_hosts: list[str]
    search: str = ""
    sort: str = "host"
    pagination: PaginationState | None = None

    @property
    def runtime(self) -> RuntimeState:
        return RuntimeState(current_host=self.current_host)

    @property
    def query(self) -> QueryState:
        return QueryState(
            search=self.search, sort=self.sort, pagination=self.pagination
        )


@dataclass(frozen=True)
class DiagnosticsPageState:
    current_host: str
    context: str
    messages: list[str]
    findings: list[DiagnosticFinding] = field(default_factory=list)
    warning_state: object | None = None

    @property
    def runtime(self) -> RuntimeState:
        return RuntimeState(current_host=self.current_host, context=self.context)

    @property
    def diagnostics_state(self) -> DiagnosticsState:
        return DiagnosticsState(
            messages=list(self.messages), findings=list(self.findings)
        )


@dataclass(frozen=True)
class SymlinkPlanRow:
    host: str
    scope: str
    source: str
    target: str
    file_type: str
    executable: bool
    executable_hint: bool


@dataclass(frozen=True)
class SymlinkApplySummary:
    created: int
    skipped: int
    errors: int
    backups: int
    error_messages: list[str]


@dataclass(frozen=True)
class SymlinksPageState:
    current_host: str
    available_hosts: list[str]
    selected_hosts: list[str]
    rows: list[SymlinkPlanRow]
    total_links: int
    summary: str
    error: str | None = None
    apply_summary: SymlinkApplySummary | None = None
    preview_id: str | None = None
    plan_digest: str | None = None
    preview_expires_at: float | None = None

    @property
    def runtime(self) -> RuntimeState:
        return RuntimeState(current_host=self.current_host)


@dataclass(frozen=True)
class ZshSourceRow:
    logical_name: str
    target: str
    phase: str
    category: str
    order: int


@dataclass(frozen=True)
class ZshToolRow:
    name: str
    phase: str
    order: int
    enabled: bool
    available: bool
    active_for_host: bool
    description: str


@dataclass(frozen=True)
class ZshPageState:
    current_host: str
    context: str
    rendered_files: list[tuple[str, str]]
    source_rows: list[ZshSourceRow]
    tools: list[ZshToolRow]
    diagnostics: list[str]
    findings: list[DiagnosticFinding] = field(default_factory=list)
    error: str | None = None

    @property
    def runtime(self) -> RuntimeState:
        return RuntimeState(current_host=self.current_host, context=self.context)

    @property
    def diagnostics_state(self) -> DiagnosticsState:
        return DiagnosticsState(
            messages=list(self.diagnostics), findings=list(self.findings)
        )


@dataclass(frozen=True)
class ShellAssetRow:
    name: str
    scope: str
    host: str
    enabled: bool
    summary: str
    active_for_runtime: bool


@dataclass(frozen=True)
class ShellAssetFamilyState:
    kind: str
    count: int
    rows: list[ShellAssetRow]
    diagnostics: list[str]
    inventory: list[str]
    findings: list[DiagnosticFinding] = field(default_factory=list)


@dataclass(frozen=True)
class ShellAssetsPageState:
    current_host: str
    context: str
    families: list[ShellAssetFamilyState]

    @property
    def runtime(self) -> RuntimeState:
        return RuntimeState(current_host=self.current_host, context=self.context)

    @property
    def diagnostics_state(self) -> DiagnosticsState:
        return DiagnosticsState(
            messages=[item for family in self.families for item in family.diagnostics],
            findings=[
                finding for family in self.families for finding in family.findings
            ],
        )

    @property
    def inventory_state(self) -> InventoryState:
        return InventoryState(
            items=[item for family in self.families for item in family.inventory]
        )


@dataclass(frozen=True)
class BinaryRow:
    name: str
    scope: str
    host: str
    kind: str
    language: str
    enabled: bool
    exists: bool
    completion_status: str
    description: str


@dataclass(frozen=True)
class BinariesPageState:
    rows: list[BinaryRow]
    inventory: list[str]
    diagnostics: list[str]
    findings: list[DiagnosticFinding] = field(default_factory=list)
    search: str = ""
    sort: str = "name"
    pagination: PaginationState | None = None

    @property
    def diagnostics_state(self) -> DiagnosticsState:
        return DiagnosticsState(
            messages=list(self.diagnostics), findings=list(self.findings)
        )

    @property
    def inventory_state(self) -> InventoryState:
        return InventoryState(items=list(self.inventory))

    @property
    def query(self) -> QueryState:
        return QueryState(
            search=self.search, sort=self.sort, pagination=self.pagination
        )


@dataclass(frozen=True)
class CompletionRow:
    name: str
    scope: str
    host: str
    kind: str
    enabled: bool
    exists: bool
    binary: str
    description: str


@dataclass(frozen=True)
class CompletionsPageState:
    rows: list[CompletionRow]
    inventory: list[str]
    diagnostics: list[str]
    findings: list[DiagnosticFinding] = field(default_factory=list)
    search: str = ""
    sort: str = "name"
    pagination: PaginationState | None = None

    @property
    def diagnostics_state(self) -> DiagnosticsState:
        return DiagnosticsState(
            messages=list(self.diagnostics), findings=list(self.findings)
        )

    @property
    def inventory_state(self) -> InventoryState:
        return InventoryState(items=list(self.inventory))

    @property
    def query(self) -> QueryState:
        return QueryState(
            search=self.search, sort=self.sort, pagination=self.pagination
        )


def _normalized_search(search: str | None) -> str:
    return str(search or "").strip().lower()


def _matches_search(values: list[object], search: str | None) -> bool:
    query = _normalized_search(search)
    if not query:
        return True
    haystack = " ".join(str(value or "").lower() for value in values)
    return query in haystack


def _safe_bool_sort(value: bool) -> tuple[int, str]:
    return (0 if value else 1, str(value).lower())


def resolve_runtime(
    host: str | None = None, context: str | None = None
) -> tuple[str, str]:
    if current_runtime() is not None:
        from dotcli.zsh import resolve_runtime as resolve_shell_runtime

        resolved = resolve_shell_runtime(host, context)
        return resolved["host"], resolved["context"]
    resolved_host = host or get_host()
    resolved_context = context or "default"
    return resolved_host, resolved_context


def load_hosts_state(
    host: str | None = None,
    *,
    search: str | None = None,
    sort: str = "host",
    page: int | None = None,
    page_size: int | None = None,
) -> HostsPageState:
    current_host, _ = resolve_runtime(host=host)
    _, hosts_data = load_hosts_manifest(
        path=hosts_file(), legacy_paths=list(legacy_hosts_files())
    )
    canonical_hosts = sorted(
        str(name) for name, metadata in hosts_data.items() if isinstance(metadata, dict)
    )
    rows = [
        {
            "host": name,
            "user": str(metadata.get("user", "")),
            "ip": str(metadata.get("ip", "")),
            "enabled": "yes" if metadata.get("enabled", True) else "no",
        }
        for name, metadata in hosts_data.items()
        if isinstance(metadata, dict)
    ]
    rows = [
        row
        for row in rows
        if _matches_search(
            [row["host"], row["user"], row["ip"], row["enabled"]], search
        )
    ]
    allowed_sort = {"host", "user", "ip", "enabled"}
    sort_key = sort if sort in allowed_sort else "host"
    rows = sorted(rows, key=lambda row: (row.get(sort_key, ""), row.get("host", "")))
    rows, pagination = _paginate_rows(rows, page=page, page_size=page_size)
    return HostsPageState(
        current_host=current_host,
        rows=rows,
        known_hosts=canonical_hosts,
        search=str(search or ""),
        sort=sort_key,
        pagination=pagination,
    )


def load_diagnostics_state(
    host: str | None = None, context: str | None = None
) -> DiagnosticsPageState:
    current_host, current_context = resolve_runtime(host=host, context=context)
    findings = [
        *_doctor_findings("zsh", zsh_service.zsh_doctor(current_host, current_context)),
        *_doctor_findings("binary", binaries_service.binary_doctor()),
        *_doctor_findings("completion", completions_service.completion_doctor()),
    ]
    messages = messages_from_findings(findings)
    if not messages:
        messages.append("No diagnostics reported by shared services.")
    return DiagnosticsPageState(
        current_host=current_host,
        context=current_context,
        messages=messages,
        findings=findings,
        warning_state=build_diagnostics_warning_state(findings),
    )


def load_dashboard_state(
    host: str | None = None, context: str | None = None
) -> DashboardPageState:
    hosts_state = load_hosts_state(host=host)
    diagnostics_state = load_diagnostics_state(
        host=hosts_state.current_host, context=context
    )
    cards = [
        DashboardCard(
            title="Current host",
            value=hosts_state.current_host,
            detail=f"Context: {diagnostics_state.context}",
        ),
        DashboardCard(
            title="Known hosts",
            value=str(len(hosts_state.known_hosts)),
            detail="Hosts registered in hosts.yaml",
        ),
        DashboardCard(
            title="Diagnostics",
            value=str(
                getattr(
                    getattr(diagnostics_state, "diagnostics_state", None),
                    "actionable_count",
                    len(getattr(diagnostics_state, "messages", [])),
                )
            ),
            detail="Actionable issues reported by shared services",
        ),
    ]
    return DashboardPageState(
        current_host=hosts_state.current_host,
        context=diagnostics_state.context,
        cards=cards,
        diagnostics=diagnostics_state.messages,
        known_hosts=hosts_state.known_hosts,
    )


def _available_hosts() -> list[str]:
    return load_hosts_state().known_hosts


def _doctor_findings(source: str, items: Any) -> list[DiagnosticFinding]:
    return findings_from_items(source, items or [])


def _doctor_messages(source: str, items: Any) -> list[str]:
    return [finding.message for finding in _doctor_findings(source, items)]


_SYMLINK_PREVIEW_TTL_SECONDS = 300.0
_symlink_preview_lock = threading.Lock()
_symlink_previews: dict[str, dict[str, Any]] = {}


def _symlink_plan_digest(selected_hosts: list[str], rows: list[SymlinkPlanRow]) -> str:
    payload = {
        "selected_hosts": list(selected_hosts),
        "rows": [asdict(row) for row in rows],
    }
    rendered = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def _prune_symlink_previews(now: float | None = None) -> None:
    current = time.time() if now is None else float(now)
    expired = [
        preview_id
        for preview_id, record in _symlink_previews.items()
        if float(record["expires_at"]) <= current
    ]
    for preview_id in expired:
        _symlink_previews.pop(preview_id, None)


def _store_symlink_preview(
    *,
    current_host: str,
    selected_hosts: list[str],
    rows: list[SymlinkPlanRow],
    plan: dict[str, list[Any]],
) -> tuple[str, str, float]:
    import secrets

    preview_id = secrets.token_urlsafe(24)
    digest = _symlink_plan_digest(selected_hosts, rows)
    expires_at = time.time() + _SYMLINK_PREVIEW_TTL_SECONDS
    with _symlink_preview_lock:
        _prune_symlink_previews()
        _symlink_previews[preview_id] = {
            "current_host": current_host,
            "selected_hosts": list(selected_hosts),
            "rows": list(rows),
            "plan": plan,
            "digest": digest,
            "expires_at": expires_at,
        }
    return preview_id, digest, expires_at


def _get_symlink_preview(preview_id: str) -> dict[str, Any]:
    from dotcli.errors import ValidationError

    rendered = str(preview_id or "").strip()
    if not rendered:
        raise ValidationError("Preview the symlink plan before applying it.")
    with _symlink_preview_lock:
        _prune_symlink_previews()
        record = _symlink_previews.get(rendered)
        if record is None:
            raise ValidationError(
                "The symlink preview is missing or expired. Preview the plan again before applying."
            )
        return dict(record)


def _build_symlink_rows(plan: dict[str, list[Any]]) -> list[SymlinkPlanRow]:
    rows: list[SymlinkPlanRow] = []
    for host_name, specs in plan.items():
        for spec in specs:
            rows.append(
                SymlinkPlanRow(
                    host=str(getattr(spec, "host", host_name)),
                    scope=str(getattr(spec, "scope", "")),
                    source=str(getattr(spec, "source", "")),
                    target=str(getattr(spec, "target", "")),
                    file_type=str(getattr(spec, "file_type", "")),
                    executable=bool(getattr(spec, "executable", False)),
                    executable_hint=bool(getattr(spec, "executable_hint", False)),
                )
            )
    return rows


def _load_symlink_plan(
    host: str | None = None, all_hosts: bool = False
) -> tuple[str, list[str], list[SymlinkPlanRow], dict[str, list[Any]]]:
    current_host, _ = resolve_runtime(host=host)
    config = load_symlink_config(Path(config_file()), legacy_config_files())
    selected_hosts = resolve_target_hosts(
        config,
        host=host,
        all_hosts=all_hosts,
        hosts=None,
        current_host=current_host,
    )
    plan = plan_symlinks(
        config,
        target_hosts=selected_hosts,
        dotfiles_dir=runtime_path("dotfiles", DOTFILES_DIR),
        home_dir=runtime_home(),
    )
    return current_host, selected_hosts, _build_symlink_rows(plan), plan


def _load_symlink_plan_state(
    host: str | None = None, all_hosts: bool = False
) -> tuple[str, list[str], list[SymlinkPlanRow]]:
    current_host, selected_hosts, rows, _ = _load_symlink_plan(
        host=host, all_hosts=all_hosts
    )
    return current_host, selected_hosts, rows


def load_symlinks_state(
    host: str | None = None, all_hosts: bool = False
) -> SymlinksPageState:
    try:
        current_host, selected_hosts, rows = _load_symlink_plan_state(
            host=host, all_hosts=all_hosts
        )
        total_links = len(rows)
        summary = f"{total_links} links planned across {len(selected_hosts)} host(s)"
        return SymlinksPageState(
            current_host=current_host,
            available_hosts=_available_hosts(),
            selected_hosts=selected_hosts,
            rows=rows,
            total_links=total_links,
            summary=summary,
        )
    except DotcliError as exc:
        return SymlinksPageState(
            current_host=host or get_host(),
            available_hosts=_available_hosts(),
            selected_hosts=[],
            rows=[],
            total_links=0,
            summary="No plan available.",
            error=_redact_sensitive_text(exc),
        )


def preview_symlinks_state(
    host: str | None = None, all_hosts: bool = False
) -> SymlinksPageState:
    try:
        current_host, selected_hosts, rows, plan = _load_symlink_plan(
            host=host, all_hosts=all_hosts
        )
        preview_id, digest, expires_at = _store_symlink_preview(
            current_host=current_host,
            selected_hosts=selected_hosts,
            rows=rows,
            plan=plan,
        )
        total_links = len(rows)
        return SymlinksPageState(
            current_host=current_host,
            available_hosts=_available_hosts(),
            selected_hosts=selected_hosts,
            rows=rows,
            total_links=total_links,
            summary=f"{total_links} links planned across {len(selected_hosts)} host(s)",
            preview_id=preview_id,
            plan_digest=digest,
            preview_expires_at=expires_at,
        )
    except DotcliError as exc:
        return SymlinksPageState(
            current_host=host or get_host(),
            available_hosts=_available_hosts(),
            selected_hosts=[],
            rows=[],
            total_links=0,
            summary="No plan available.",
            error=_redact_sensitive_text(exc),
        )


def apply_symlinks_state(
    host: str | None = None,
    all_hosts: bool = False,
    force: bool = False,
    *,
    preview_id: str | None = None,
    plan_digest: str | None = None,
    require_preview: bool = False,
) -> SymlinksPageState:
    if require_preview or preview_id is not None or plan_digest is not None:
        from dotcli.errors import ValidationError

        record = _get_symlink_preview(str(preview_id or ""))
        expected_digest = str(record["digest"])
        if not plan_digest or str(plan_digest) != expected_digest:
            raise ValidationError(
                "The submitted symlink preview digest does not match the reviewed plan. Preview again."
            )
        current_host, selected_hosts, rows, current_plan = _load_symlink_plan(
            host=host, all_hosts=all_hosts
        )
        current_digest = _symlink_plan_digest(selected_hosts, rows)
        if current_digest != expected_digest:
            raise ValidationError(
                "The symlink configuration changed after preview. No changes were applied; preview the plan again."
            )
        if selected_hosts != list(record["selected_hosts"]):
            raise ValidationError(
                "The selected symlink hosts changed after preview. Preview the plan again."
            )
        state = SymlinksPageState(
            current_host=current_host,
            available_hosts=_available_hosts(),
            selected_hosts=selected_hosts,
            rows=list(record["rows"]),
            total_links=len(record["rows"]),
            summary=f"{len(record['rows'])} links planned across {len(selected_hosts)} host(s)",
            preview_id=str(preview_id),
            plan_digest=expected_digest,
            preview_expires_at=float(record["expires_at"]),
        )
        plan = record["plan"]
        # The current-plan digest check above binds this immutable stored plan to
        # the configuration the user actually reviewed.
        del current_plan
    else:
        # Backward-compatible internal API path. The Web route always requires a
        # preview token; non-Web callers can still use the historical helper.
        state = load_symlinks_state(host=host, all_hosts=all_hosts)
        if state.error:
            return state
        config = load_symlink_config(Path(config_file()), legacy_config_files())
        plan = plan_symlinks(
            config,
            target_hosts=state.selected_hosts,
            dotfiles_dir=runtime_path("dotfiles", DOTFILES_DIR),
            home_dir=runtime_home(),
        )
    result = apply_symlink_plan(
        plan,
        tracking_base=tracking_dir(),
        force=force,
    )
    summary = SymlinkApplySummary(
        created=len(result.get("created", [])),
        skipped=len(result.get("skipped", [])),
        errors=len(result.get("errors", [])),
        backups=len(result.get("backups", [])),
        error_messages=[str(message) for message in result.get("errors", [])],
    )
    apply_error = None
    if result.get("errors"):
        apply_error = (
            "Symlink reconciliation failed; ownership state was not committed."
        )
    return SymlinksPageState(
        current_host=state.current_host,
        available_hosts=state.available_hosts,
        selected_hosts=state.selected_hosts,
        rows=state.rows,
        total_links=state.total_links,
        summary=state.summary,
        error=apply_error or state.error,
        apply_summary=summary,
        preview_id=getattr(state, "preview_id", None),
        plan_digest=getattr(state, "plan_digest", None),
        preview_expires_at=getattr(state, "preview_expires_at", None),
    )


def _relative_or_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Path):
        return str(value)
    return str(value)


def load_zsh_state(host: str | None = None, context: str | None = None) -> ZshPageState:
    current_host, current_context = resolve_runtime(host=host, context=context)
    try:
        rendered = zsh_service.render_zsh(
            current_host, dry_run=True, context=current_context
        )
        source_rows = [
            ZshSourceRow(
                logical_name=str(row.get("logical_name", "")),
                target=str(row.get("target", "")),
                phase=str(row.get("phase_public") or row.get("phase") or ""),
                category=str(row.get("category", "")),
                order=int(row.get("order", 0)),
            )
            for row in zsh_service.source_rows(current_host, current_context)
        ]
        tools = [
            ZshToolRow(
                name=str(row.get("name", "")),
                phase=str(row.get("phase", "")),
                order=int(row.get("order", 0)),
                enabled=bool(row.get("enabled", False)),
                available=bool(row.get("available", False)),
                active_for_host=bool(row.get("active_for_host", False)),
                description=str(row.get("description", "")),
            )
            for row in zsh_service.tool_rows(current_host, current_context)
        ]
        findings = _doctor_findings(
            "zsh", zsh_service.startup_doctor(current_host, current_context)
        )
        diagnostics = messages_from_findings(findings)
        if not diagnostics:
            diagnostics.append("No zsh startup issues reported.")
        rendered_files = [
            (str(name), str(content)) for name, content in sorted(rendered.items())
        ]
        return ZshPageState(
            current_host=current_host,
            context=current_context,
            rendered_files=rendered_files,
            source_rows=source_rows,
            tools=tools,
            diagnostics=diagnostics,
            findings=findings,
        )
    except DotcliError as exc:
        return ZshPageState(
            current_host=current_host,
            context=current_context,
            rendered_files=[],
            source_rows=[],
            tools=[],
            diagnostics=[],
            error=_redact_sensitive_text(exc),
        )


def _load_shell_asset_family(
    kind: str, host: str, context: str
) -> ShellAssetFamilyState:
    row_loader = {
        "alias": shell_assets_service.alias_rows,
        "env": shell_assets_service.env_rows,
        "function": shell_assets_service.function_rows,
    }[kind]
    doctor_loader = {
        "alias": shell_assets_service.alias_doctor,
        "env": shell_assets_service.env_doctor,
        "function": shell_assets_service.function_doctor,
    }[kind]
    inventory_loader = {
        "alias": shell_assets_service.alias_inventory,
        "env": shell_assets_service.env_inventory,
        "function": shell_assets_service.function_inventory,
    }[kind]

    rows = [
        ShellAssetRow(
            name=str(row.get("name") or row.get("key") or ""),
            scope=str(row.get("scope", "")),
            host=str(row.get("host", "")),
            enabled=bool(row.get("enabled", False)),
            summary=str(
                row.get("value") or row.get("description") or row.get("body") or ""
            ),
            active_for_runtime=bool(row.get("active_for_runtime", False)),
        )
        for row in row_loader(host, context)
    ]
    inventory = [
        f"{item.get('kind', '')}: {item.get('scope', '')}:{item.get('host', '')} {item.get('path', '')}"
        for item in inventory_loader()
    ]
    findings = _doctor_findings(kind, doctor_loader(host, context))
    diagnostics = messages_from_findings(findings)
    if not diagnostics:
        diagnostics.append("No issues reported.")
    return ShellAssetFamilyState(
        kind=kind,
        count=len(rows),
        rows=rows,
        diagnostics=diagnostics,
        inventory=inventory,
        findings=findings,
    )


def load_shell_assets_state(
    host: str | None = None, context: str | None = None
) -> ShellAssetsPageState:
    current_host, current_context = resolve_runtime(host=host, context=context)
    families = [
        _load_shell_asset_family(kind, current_host, current_context)
        for kind in ("alias", "env", "function")
    ]
    return ShellAssetsPageState(
        current_host=current_host,
        context=current_context,
        families=families,
    )


def load_binaries_state(
    *,
    search: str | None = None,
    sort: str = "name",
    page: int | None = None,
    page_size: int | None = None,
) -> BinariesPageState:
    rows = [
        BinaryRow(
            name=str(row.get("name", "")),
            scope=str(row.get("scope", "")),
            host=str(row.get("host", "")),
            kind=str(row.get("kind", "")),
            language=str(row.get("language", "")),
            enabled=bool(row.get("enabled", False)),
            exists=bool(row.get("exists", False)),
            completion_status=str(row.get("completion_status", "")),
            description=str(row.get("description", "")),
        )
        for row in binaries_service.binary_rows()
    ]
    rows = [
        row
        for row in rows
        if _matches_search(
            [
                row.name,
                row.scope,
                row.host,
                row.kind,
                row.language,
                row.completion_status,
                row.description,
            ],
            search,
        )
    ]
    allowed_sort = {
        "name",
        "scope",
        "host",
        "kind",
        "language",
        "completion_status",
        "enabled",
        "exists",
    }
    sort_key = sort if sort in allowed_sort else "name"

    def _binary_sort_key(row: BinaryRow):
        if sort_key in {"enabled", "exists"}:
            return (_safe_bool_sort(getattr(row, sort_key)), row.name, row.host)
        return (str(getattr(row, sort_key) or "").lower(), row.name, row.host)

    rows = sorted(rows, key=_binary_sort_key)
    rows, pagination = _paginate_rows(rows, page=page, page_size=page_size)
    inventory = [
        f"{item.get('kind', '')}: {item.get('scope', '')}:{item.get('host', '')} {item.get('path', '')}"
        for item in binaries_service.inventory_rows()
    ]
    findings = _doctor_findings("binary", binaries_service.binary_doctor())
    diagnostics = messages_from_findings(findings)
    if not diagnostics:
        diagnostics.append("No binary issues reported.")
    return BinariesPageState(
        rows=rows,
        inventory=inventory,
        diagnostics=diagnostics,
        findings=findings,
        search=str(search or ""),
        sort=sort_key,
        pagination=pagination,
    )


def load_completions_state(
    *,
    search: str | None = None,
    sort: str = "name",
    page: int | None = None,
    page_size: int | None = None,
) -> CompletionsPageState:
    rows = [
        CompletionRow(
            name=str(row.get("name", "")),
            scope=str(row.get("scope", "")),
            host=str(row.get("host", "")),
            kind=str(row.get("kind", "")),
            enabled=bool(row.get("enabled", False)),
            exists=bool(row.get("exists", False)),
            binary=str(row.get("binary", "")),
            description=str(row.get("description", "")),
        )
        for row in completions_service.completion_rows()
    ]
    rows = [
        row
        for row in rows
        if _matches_search(
            [row.name, row.scope, row.host, row.kind, row.binary, row.description],
            search,
        )
    ]
    allowed_sort = {"name", "scope", "host", "kind", "binary", "enabled", "exists"}
    sort_key = sort if sort in allowed_sort else "name"

    def _completion_sort_key(row: CompletionRow):
        if sort_key in {"enabled", "exists"}:
            return (_safe_bool_sort(getattr(row, sort_key)), row.name, row.host)
        return (str(getattr(row, sort_key) or "").lower(), row.name, row.host)

    rows = sorted(rows, key=_completion_sort_key)
    rows, pagination = _paginate_rows(rows, page=page, page_size=page_size)
    inventory = [
        f"{item.get('kind', '')}: {item.get('scope', '')}:{item.get('host', '')} {item.get('path', '')}"
        for item in completions_service.completion_inventory()
    ]
    findings = _doctor_findings("completion", completions_service.completion_doctor())
    diagnostics = messages_from_findings(findings)
    if not diagnostics:
        diagnostics.append("No completion issues reported.")
    return CompletionsPageState(
        rows=rows,
        inventory=inventory,
        diagnostics=diagnostics,
        findings=findings,
        search=str(search or ""),
        sort=sort_key,
        pagination=pagination,
    )


@dataclass(frozen=True)
class ToolPageState:
    current_host: str
    context: str
    rows: list[ZshToolRow]
    diagnostics: list[str]
    findings: list[DiagnosticFinding] = field(default_factory=list)
    search: str = ""
    sort: str = "name"
    pagination: PaginationState | None = None

    @property
    def runtime(self) -> RuntimeState:
        return RuntimeState(current_host=self.current_host, context=self.context)

    @property
    def diagnostics_state(self) -> DiagnosticsState:
        return DiagnosticsState(
            messages=list(self.diagnostics), findings=list(self.findings)
        )

    @property
    def query(self) -> QueryState:
        return QueryState(
            search=self.search, sort=self.sort, pagination=self.pagination
        )


@dataclass(frozen=True)
class OperationHostRow:
    host: str
    online: bool
    reachable: str


OperationResultEntry = ActionResultEntry
OperationActionResult = ActionResultState


@dataclass(frozen=True)
class OperationsPageState:
    current_host: str
    hosts: list[OperationHostRow]
    git_available: bool
    rsync_available: bool
    selected_hosts: list[str]
    result: OperationActionResult | None = None
    diagnostics: list[str] | None = None
    error_state: object | None = None
    recent_jobs: list[dict[str, Any]] | None = None

    @property
    def runtime(self) -> RuntimeState:
        return RuntimeState(current_host=self.current_host)

    @property
    def diagnostics_state(self) -> DiagnosticsState:
        return DiagnosticsState(messages=list(self.diagnostics or []))

    @property
    def action_result(self) -> OperationActionResult | None:
        return self.result


def load_tools_state(
    host: str | None = None,
    context: str | None = None,
    *,
    search: str | None = None,
    sort: str = "name",
    page: int | None = None,
    page_size: int | None = None,
) -> ToolPageState:
    current_host, current_context = resolve_runtime(host=host, context=context)
    rows = [
        ZshToolRow(
            name=str(row.get("name", "")),
            phase=str(row.get("phase", "")),
            order=int(row.get("order", 0)),
            enabled=bool(row.get("enabled", False)),
            available=bool(row.get("available", False)),
            active_for_host=bool(row.get("active_for_host", False)),
            description=str(row.get("description", "")),
        )
        for row in zsh_service.tool_rows(current_host, current_context)
    ]
    rows = [
        row
        for row in rows
        if _matches_search([row.name, row.phase, row.description, row.order], search)
    ]
    allowed_sort = {"name", "phase", "order", "enabled", "available", "active_for_host"}
    sort_key = sort if sort in allowed_sort else "name"

    def _tool_sort_key(row: ZshToolRow):
        if sort_key in {"enabled", "available", "active_for_host"}:
            return (_safe_bool_sort(bool(getattr(row, sort_key))), row.name, row.phase)
        if sort_key == "order":
            return (int(row.order), row.name, row.phase)
        return (str(getattr(row, sort_key) or "").lower(), row.name, row.phase)

    rows = sorted(rows, key=_tool_sort_key)
    rows, pagination = _paginate_rows(rows, page=page, page_size=page_size)
    findings = _doctor_findings(
        "tool", zsh_service.tool_doctor(None, current_host, current_context)
    )
    diagnostics = messages_from_findings(findings)
    if not diagnostics:
        diagnostics.append("No tool issues reported.")
    return ToolPageState(
        current_host=current_host,
        context=current_context,
        rows=rows,
        diagnostics=diagnostics,
        findings=findings,
        search=str(search or ""),
        sort=sort_key,
        pagination=pagination,
    )


def _operation_hosts() -> list[str]:
    return sorted(str(host) for host in rsync_service.get_hosts())


def _operation_capabilities() -> tuple[bool, bool, list[str], list[str]]:
    diagnostics: list[str] = []
    git_available = shutil.which("git") is not None
    if not git_available:
        diagnostics.append("Git operations are unavailable: git executable is missing.")

    try:
        hosts = _operation_hosts()
        host_error = None
    except DotcliError as exc:
        hosts = []
        host_error = str(exc)
    rsync_executable = shutil.which("rsync") is not None
    rsync_available = rsync_executable and host_error is None and bool(hosts)
    if host_error:
        diagnostics.append(f"Rsync host discovery failed: {host_error}")
    elif not rsync_executable:
        diagnostics.append(
            "Rsync operations are unavailable: rsync executable is missing."
        )
    elif not hosts:
        diagnostics.append(
            "Rsync operations are unavailable: no configured hosts were found."
        )
    return git_available, rsync_available, hosts, diagnostics


OPERATION_ACTIONS = {
    "git-status",
    "git-pull",
    "git-push",
    "git-resolve",
    "rsync-sync",
    "rsync-exec",
}
GIT_OPERATION_ACTIONS = {"git-status", "git-pull", "git-push", "git-resolve"}
RSYNC_OPERATION_ACTIONS = {"rsync-sync", "rsync-exec"}


def validate_operation_request(
    action: str,
    state: OperationsPageState,
    *,
    command: str | None = None,
    hosts: list[str] | None = None,
    all_hosts: bool = False,
    host: str | None = None,
    git_remote: bool = False,
) -> None:
    """Validate Web operation grammar and advertised capabilities before enqueueing.

    The Web UI must fail fast before starting a background job when the form
    action is unknown, a required capability is unavailable, or required command
    fields are absent.  This keeps route validation in sync with the controls the
    page advertises.
    """
    from dotcli.errors import ValidationError

    normalized = str(action or "").strip().lower()
    if normalized not in OPERATION_ACTIONS:
        allowed = ", ".join(sorted(OPERATION_ACTIONS))
        raise ValidationError(
            f"Unsupported operation action '{action}'. Allowed actions: {allowed}."
        )
    if normalized in GIT_OPERATION_ACTIONS and not state.git_available:
        raise ValidationError("Git operations are unavailable on this host.")
    if normalized in RSYNC_OPERATION_ACTIONS and not state.rsync_available:
        raise ValidationError("Rsync operations are unavailable on this host.")
    if normalized == "rsync-exec" and not str(command or "").strip():
        raise ValidationError("Remote command is required for rsync exec.")
    if normalized in RSYNC_OPERATION_ACTIONS:
        _resolve_rsync_operation_targets(state, hosts, host, all_hosts)
    if git_remote:
        _resolve_git_operation_targets(normalized, hosts, all_hosts)


def _resolve_git_operation_targets(action, hosts, all_hosts):
    from dotcli.errors import ValidationError

    if action == "git-pull" and not all_hosts:
        raise ValidationError("Git pull propagation requires all hosts.")
    if action == "git-push" and not all_hosts and not hosts:
        raise ValidationError("Select Git propagation targets or all hosts.")
    return git_service.select_git_targets(
        action,
        selected=list(hosts or []) if action == "git-push" else [],
        all_hosts=all_hosts,
    )


def _resolve_rsync_operation_targets(state, hosts, host, all_hosts):
    return rsync_service.select_rsync_targets(
        [row.host for row in state.hosts],
        current=get_host() if all_hosts else "",
        selected=list(hosts or ([host] if host else [state.current_host])),
        all_hosts=all_hosts,
    )


def load_operations_state(
    host: str | None = None,
    *,
    selected_hosts: list[str] | None = None,
    probe_reachability: bool = False,
) -> OperationsPageState:
    current_host, _ = resolve_runtime(host=host)
    hosts = []
    git_available, rsync_available, operation_hosts, diagnostics = (
        _operation_capabilities()
    )
    for item in operation_hosts:
        if probe_reachability:
            try:
                online = bool(rsync_service.is_host_online(item))
            except DotcliError as exc:
                online = False
                diagnostics.append(str(exc))
            reachable = "online" if online else "offline"
        else:
            online = False
            reachable = "not probed"
        hosts.append(OperationHostRow(host=item, online=online, reachable=reachable))
    if not diagnostics:
        diagnostics.append(
            "Operations are available through the shared git and rsync services."
        )
    normalized_selected = [value for value in (selected_hosts or []) if value]
    return OperationsPageState(
        current_host=current_host,
        hosts=hosts,
        git_available=git_available,
        rsync_available=rsync_available,
        selected_hosts=normalized_selected,
        diagnostics=diagnostics,
        error_state=None,
    )


def _capture_service_call(
    func,
    *args,
    emit: Callable[[str], None] | None = None,
    confidential_output: bool = False,
    **kwargs,
) -> tuple[bool, str]:
    import contextlib
    import io

    class _QueueWriter(io.TextIOBase):
        def __init__(self, callback: Callable[[str], None] | None = None):
            self.callback = callback
            self._parts: list[str] = []
            self._pending = ""

        def writable(self) -> bool:
            return True

        def write(self, value: str) -> int:
            text = str(value)
            if confidential_output:
                return len(text)
            self._parts.append(text)
            if self.callback:
                self._pending += text
                while "\n" in self._pending:
                    line, self._pending = self._pending.split("\n", 1)
                    if line != "":
                        self.callback(line)
            return len(text)

        def flush(self) -> None:
            if self.callback and self._pending != "":
                self.callback(self._pending)
                self._pending = ""

        def render(self) -> str:
            self.flush()
            return "".join(self._parts).strip()

    writer = _QueueWriter(None)
    checkpoint()
    try:
        with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(writer):
            result = func(*args, **kwargs)
        ok = (
            bool(result.ok)
            if hasattr(result, "ok")
            else operation_exit_code(result) == 0
        )
        output = (
            (
                "Remote command output withheld."
                if ok
                else (
                    "Remote command failed; remote effects may be uncertain; no automatic replay."
                    if getattr(result, "remote_effects_uncertain", False)
                    else "Remote command failed; details withheld."
                )
            )
            if confidential_output
            else _redact_sensitive_text(writer.render())
        )
        if output and emit:
            for line in output.splitlines():
                emit(line)
        if not output:
            output = "Completed successfully." if ok else "Command reported failure."
            if emit:
                emit(output)
        return ok, output
    except OperationReportedFailure as exc:
        message = (
            "Remote command failed; details withheld."
            if confidential_output
            else _redact_sensitive_text(exc)
        )
        if emit:
            emit(message)
        return False, message
    except Exception as exc:
        if confidential_output:
            from dotcli.cancellation import OperationCancelled

            if isinstance(exc, OperationCancelled):
                raise
            if isinstance(exc, SupervisionError):
                raise SupervisionError(
                    "Remote command supervision failed; details withheld.",
                    recovery_required=exc.recovery_required,
                ) from None
            translated = translate_legacy_error(exc)
            for kind in (
                ValidationError,
                NotFoundError,
                PermissionError,
                ExternalServiceError,
                DotcliError,
            ):
                if isinstance(translated, kind):
                    raise kind("Remote command failed; details withheld.") from None
            raise DotcliError("Remote command failed; details withheld.") from None
        raise


def _build_operation_scope(target_hosts: list[str]) -> str:
    if not target_hosts:
        return "current host"
    if len(target_hosts) == 1:
        return target_hosts[0]
    return f"{len(target_hosts)} hosts"


def _summarize_operation(entries: list[OperationResultEntry]) -> str:
    successes = sum(1 for entry in entries if entry.ok)
    failures = len(entries) - successes
    if not entries:
        return "No targets selected."
    if failures == 0:
        return f"Completed for {successes} target(s)."
    return f"Completed with {failures} failure(s) across {len(entries)} target(s)."


def _execute_operation_action(
    action: str,
    *,
    host: str | None = None,
    hosts: list[str] | None = None,
    all_hosts: bool = False,
    command: str | None = None,
    dry_run: bool = True,
    verbose: bool = False,
    git_remote: bool = False,
    emit: Callable[[str], None] | None = None,
) -> OperationsPageState:
    selected_hosts = [value for value in (hosts or []) if value]
    state = load_operations_state(host=host, selected_hosts=selected_hosts)
    validate_operation_request(
        action,
        state,
        command=command,
        hosts=selected_hosts,
        all_hosts=all_hosts,
        host=host,
        git_remote=git_remote,
    )
    normalized = str(action or "").strip().lower()

    def _emit(line: str) -> None:
        if emit and str(line) != "":
            emit(str(line))

    target_hosts = (
        _resolve_rsync_operation_targets(state, selected_hosts, host, all_hosts)
        if normalized in RSYNC_OPERATION_ACTIONS
        else ["local"]
    )

    def capture_unit(kind, func, *args, **kwargs):
        return execute_unit(
            kind,
            lambda: _capture_service_call(func, *args, **kwargs),
            succeeded=lambda result: result[0],
        )

    if normalized == "git-resolve":
        declare_plan(("local", 1))

    if normalized == "git-status":
        _emit("Starting git status on local repository...")
        ok, output = _capture_service_call(
            git_service.git_status, dry_run=dry_run, verbose=verbose, emit=emit
        )
        entries = [OperationResultEntry(target="local", ok=ok, output=output)]
        result = OperationActionResult(
            "git status",
            "local",
            ok,
            dry_run,
            entries,
            ["local"],
            _summarize_operation(entries),
        )
    elif normalized in {"git-pull", "git-push"}:
        remote_hosts = (
            _resolve_git_operation_targets(normalized, selected_hosts, all_hosts)
            if git_remote
            else []
        )
        entries = []

        def local_git():
            _emit(f"Starting {normalized.replace('-', ' ')} on local repository...")
            if normalized == "git-push":
                ok, output = _capture_service_call(
                    git_service.git_push,
                    dry_run=dry_run,
                    verbose=verbose,
                    auto_add=False,
                    emit=emit,
                )
            else:
                ok, output = _capture_service_call(
                    git_service.git_pull,
                    dry_run=dry_run,
                    verbose=verbose,
                    emit=emit,
                )
            entries.append(OperationResultEntry(target="local", ok=ok, output=output))
            return ok

        def remote_git(target, remote_command):
            _emit(f"Starting Git propagation for {target}...")
            ok, output = _capture_service_call(
                rsync_service.rsync_exec,
                target,
                remote_command,
                dry_run=dry_run,
                verbose=verbose,
                emit=emit,
            )
            entries.append(OperationResultEntry(target=target, ok=ok, output=output))
            return ok

        outcomes = git_service.execute_git_plan(
            normalized, remote_hosts, local=local_git, remote=remote_git
        )
        by_target = {entry.target: entry for entry in entries}
        entries = [
            OperationResultEntry(
                target=item.target,
                ok=item.ok,
                output=item.reason
                or (
                    by_target[item.target].output
                    + (
                        "\nEffects uncertain; reconcile before retrying."
                        if item.uncertain
                        else ""
                    )
                ),
            )
            for item in outcomes
        ]
        target_hosts = (
            ["local", *remote_hosts]
            if normalized == "git-push"
            else [*remote_hosts, "local"]
        )
        result = OperationActionResult(
            normalized.replace("-", " "),
            _build_operation_scope(target_hosts),
            all(entry.ok for entry in entries),
            dry_run,
            entries,
            target_hosts,
            _summarize_operation(entries),
        )
    elif normalized == "git-resolve":
        _emit("Starting git resolve on local repository...")
        ok, output = capture_unit(
            "local",
            git_service.resolve_conflicts,
            dry_run=dry_run,
            verbose=verbose,
            emit=emit,
        )
        entries = [OperationResultEntry(target="local", ok=ok, output=output)]
        result = OperationActionResult(
            "git resolve",
            "local",
            ok,
            dry_run,
            entries,
            ["local"],
            _summarize_operation(entries),
        )
    elif normalized in {"rsync-sync", "rsync-exec"}:
        if normalized == "rsync-exec":
            rendered = str(command or "").strip()
            if not rendered:
                entries = [
                    OperationResultEntry(
                        target=_build_operation_scope(target_hosts),
                        ok=False,
                        output="Remote command is required.",
                    )
                ]
                result = OperationActionResult(
                    "rsync exec",
                    _build_operation_scope(target_hosts),
                    False,
                    dry_run,
                    entries,
                    target_hosts,
                    _summarize_operation(entries),
                )
                return OperationsPageState(
                    current_host=state.current_host,
                    hosts=state.hosts,
                    git_available=state.git_available,
                    rsync_available=state.rsync_available,
                    selected_hosts=target_hosts,
                    diagnostics=state.diagnostics,
                    result=result,
                    error_state=build_operation_failure_state(
                        result.summary,
                        [entry.output for entry in entries if not entry.ok],
                    ),
                )
        entries: list[OperationResultEntry] = []
        if not target_hosts:
            entries.append(
                OperationResultEntry(
                    target="none", ok=False, output="Select at least one host."
                )
            )
        else:
            batch = rsync_service.prepare_host_batch(
                target_hosts, "sync" if normalized == "rsync-sync" else "exec"
            )

            def remote_rsync(target_host):
                _emit(f"Starting {normalized} for {target_host}...")
                if normalized == "rsync-sync":
                    return _capture_service_call(
                        rsync_service.rsync_sync,
                        target_host,
                        dry_run=dry_run,
                        verbose=verbose,
                        emit=lambda line: _emit(f"[{target_host}] {line}"),
                    )
                return _capture_service_call(
                    rsync_service.selected_rsync_exec_result,
                    target_host,
                    rendered,
                    confidential_output=True,
                    dry_run=dry_run,
                    verbose=verbose,
                    emit=lambda line: _emit(f"[{target_host}] {line}"),
                )

            outcomes = rsync_service.execute_host_batch(
                batch, remote_rsync, succeeded=lambda result: result[0]
            )
            for item in outcomes:
                output = item.reason or item.result[1]
                if item.uncertain:
                    output += "\nEffects uncertain; reconcile before retrying."
                entries.append(
                    OperationResultEntry(target=item.target, ok=item.ok, output=output)
                )
                _emit(
                    f"[{item.target}] {'Completed' if item.ok else item.reason or 'Failed'}."
                )
        result = OperationActionResult(
            "rsync sync" if normalized == "rsync-sync" else "rsync exec",
            _build_operation_scope(target_hosts),
            all(entry.ok for entry in entries),
            dry_run,
            entries,
            target_hosts,
            _summarize_operation(entries),
        )
    else:
        entries = [
            OperationResultEntry(
                target="unknown", ok=False, output="Unsupported operation."
            )
        ]
        result = OperationActionResult(
            str(action or "unknown"),
            "unsupported",
            False,
            dry_run,
            entries,
            [],
            _summarize_operation(entries),
        )

    return OperationsPageState(
        current_host=state.current_host,
        hosts=state.hosts,
        git_available=state.git_available,
        rsync_available=state.rsync_available,
        selected_hosts=result.selected_hosts,
        diagnostics=state.diagnostics,
        result=result,
        error_state=(
            None
            if result.ok
            else build_operation_failure_state(
                result.summary,
                [entry.output for entry in result.entries if not entry.ok],
            )
        ),
    )


def run_operation_action(
    action: str,
    *,
    host: str | None = None,
    hosts: list[str] | None = None,
    all_hosts: bool = False,
    command: str | None = None,
    dry_run: bool = True,
    verbose: bool = False,
    git_remote: bool = False,
) -> OperationsPageState:
    return _execute_operation_action(
        action,
        host=host,
        hosts=hosts,
        all_hosts=all_hosts,
        command=command,
        dry_run=dry_run,
        verbose=verbose,
        git_remote=git_remote,
        emit=None,
    )


def run_operation_action_with_stream(
    action: str,
    *,
    host: str | None = None,
    hosts: list[str] | None = None,
    all_hosts: bool = False,
    command: str | None = None,
    dry_run: bool = True,
    verbose: bool = False,
    git_remote: bool = False,
    emit: Callable[[str], None] | None = None,
) -> OperationsPageState:
    return _execute_operation_action(
        action,
        host=host,
        hosts=hosts,
        all_hosts=all_hosts,
        command=command,
        dry_run=dry_run,
        verbose=verbose,
        git_remote=git_remote,
        emit=emit,
    )
