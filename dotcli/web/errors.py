"""Friendly web error state builders for page and route failures."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from dotcli.errors import (
    DotcliError,
    ExternalServiceError,
    NotFoundError,
    PermissionError,
    ValidationError,
)
from dotcli.services.diagnostics import (
    DiagnosticFinding,
    findings_from_items,
    messages_from_findings,
    warning_findings,
)
from dotcli.web.security import redact_web_text


@dataclass(frozen=True)
class WebErrorState:
    title: str
    summary: str
    detail: str
    remediation: list[str]
    status_code: int
    tone: str = "error"


def _dedupe_steps(steps: Iterable[str], *, limit: int = 4) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for step in steps:
        if not step or step in seen:
            continue
        seen.add(step)
        deduped.append(step)
        if len(deduped) >= limit:
            break
    return deduped


def _remediation_steps(detail: str, path: str, exc: Exception) -> list[str]:
    lowered = detail.lower()
    steps = ["Open Diagnostics to inspect the shared-service checks before retrying."]

    if isinstance(exc, ValidationError):
        steps.insert(
            0,
            "Review the submitted values and retry with a valid host, context, or command.",
        )
    if isinstance(exc, PermissionError) or "permission" in lowered:
        steps.insert(
            0,
            "Check file, git, and SSH permissions for the current user before retrying.",
        )
    if isinstance(exc, NotFoundError) or "not found" in lowered:
        steps.insert(
            0,
            "Confirm the referenced host, file, or manifest entry exists in your dotcli config.",
        )
    if isinstance(exc, ExternalServiceError):
        steps.insert(
            0,
            "Verify git, rsync, zsh, or other external tools are installed and callable from this shell.",
        )
    if "csrf" in lowered or "token" in lowered:
        steps.insert(
            0, "Reload the page to refresh the form token, then resubmit the action."
        )
    if "confirm" in lowered or "live " in lowered or "applying changes" in lowered:
        steps.insert(
            0,
            "Preview the change first, then tick the confirmation checkbox only when you are ready for a live run.",
        )
    if "localhost" in lowered or "127.0.0.1" in lowered or "::1" in lowered:
        steps.insert(
            0,
            "Start the server on localhost, or explicitly opt in to remote binding only when you trust the network.",
        )
    if "host" in lowered:
        steps.append(
            "Review configured hosts on the Hosts page and update hosts.yaml if the target is missing."
        )
    if "context" in lowered:
        steps.append(
            "Confirm the requested runtime context exists and matches your shell asset configuration."
        )
    if "command" in lowered:
        steps.append(
            "Provide a remote command for rsync exec before submitting the form again."
        )
    if "symlink" in path:
        steps.append(
            "Preview the symlink plan again after fixing the reported config or filesystem issue."
        )
    if "operation" in path:
        steps.append(
            "Retry in dry-run mode first so you can inspect the command output safely."
        )
    if "zsh" in path or "shell" in path:
        steps.append(
            "Regenerate shell assets after correcting any missing files or host-specific configuration."
        )

    return _dedupe_steps(steps)


def build_error_state(
    exc: Exception, *, path: str, detail: str | None = None
) -> WebErrorState:
    rendered_detail = redact_web_text(detail or exc).strip() or exc.__class__.__name__

    if isinstance(exc, ValidationError):
        return WebErrorState(
            title="Request needs attention",
            summary="dotcli rejected the submitted input before running the requested action.",
            detail=rendered_detail,
            remediation=_remediation_steps(rendered_detail, path, exc),
            status_code=400,
        )
    if isinstance(exc, NotFoundError):
        return WebErrorState(
            title="Requested resource was not found",
            summary="The page loaded, but dotcli could not find a required host, file, or manifest entry.",
            detail=rendered_detail,
            remediation=_remediation_steps(rendered_detail, path, exc),
            status_code=404,
        )
    if isinstance(exc, PermissionError):
        return WebErrorState(
            title="Permission denied",
            summary="dotcli could not complete the action because the current user lacks access.",
            detail=rendered_detail,
            remediation=_remediation_steps(rendered_detail, path, exc),
            status_code=403,
        )
    if isinstance(exc, ExternalServiceError):
        return WebErrorState(
            title="External command failed",
            summary="A git, rsync, zsh, or other system-level command failed while dotcli was processing the request.",
            detail=rendered_detail,
            remediation=_remediation_steps(rendered_detail, path, exc),
            status_code=502,
        )
    if isinstance(exc, DotcliError):
        return WebErrorState(
            title="dotcli could not finish this request",
            summary="A managed service reported a recoverable application error.",
            detail=rendered_detail,
            remediation=_remediation_steps(rendered_detail, path, exc),
            status_code=500,
        )
    return WebErrorState(
        title="Unexpected server error",
        summary="The Web UI hit an unexpected failure before it could finish rendering the page.",
        detail=rendered_detail,
        remediation=_remediation_steps(rendered_detail, path, exc),
        status_code=500,
    )


def build_warning_state(
    *,
    title: str,
    summary: str,
    detail: str,
    remediation: list[str],
    path: str,
) -> WebErrorState:
    return WebErrorState(
        title=title,
        summary=summary,
        detail=detail,
        remediation=_dedupe_steps(
            [*remediation, *_remediation_steps(detail, path, RuntimeError(detail))]
        ),
        status_code=200,
        tone="warning",
    )


def build_diagnostics_warning_state(
    messages: Iterable[Any], *, path: str = "/diagnostics"
) -> WebErrorState | None:
    findings: list[DiagnosticFinding] = []
    for item in messages:
        if isinstance(item, DiagnosticFinding):
            findings.append(item)
        else:
            findings.extend(findings_from_items("diagnostics", [item]))
    actionable = warning_findings(findings)
    if not actionable:
        return None
    detail = "\n".join(messages_from_findings(actionable[:6]))
    remediation = [
        "Start with the first warning in the list and fix the underlying config or missing dependency.",
        "Re-run the affected page after each fix so you can confirm the warning count drops.",
    ]
    return build_warning_state(
        title="Diagnostics reported warnings",
        summary="Shared services returned warnings that may block shell rendering, completions, binaries, or host-specific operations.",
        detail=detail,
        remediation=remediation,
        path=path,
    )


def build_operation_failure_state(
    summary: str, failed_outputs: list[str], *, path: str = "/operations/run"
) -> WebErrorState:
    detail_parts = [summary, *[item for item in failed_outputs if item]]
    detail = "\n\n".join(detail_parts[:4]).strip()
    remediation = [
        "Review the failed target output below to isolate the first command or host that broke.",
        "Retry in dry-run mode after correcting the reported git, rsync, SSH, or filesystem issue.",
    ]
    return build_warning_state(
        title="Operation finished with failures",
        summary="dotcli ran the requested operation, but one or more targets reported a failure.",
        detail=detail,
        remediation=remediation,
        path=path,
    )
