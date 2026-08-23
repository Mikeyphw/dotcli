"""Shared diagnostic normalization and warning-policy helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from dotcli.config_io import load_yaml
from dotcli.config_validation import format_config_error, validate_warnings_config
from dotcli.errors import ValidationError
from dotcli.paths import warnings_file

VALID_LEVELS = {"warning", "info", "error", "off"}
DEFAULT_WARNING_POLICY: dict[str, Any] = {
    "warnings": {
        "default": "warning",
        "binary": {
            "completion_metadata_missing_file": "info",
        },
        "completion": {
            "missing_completion_file": "info",
        },
        "zsh": {
            "root_context_completion_minimal": "info",
        },
    }
}

_PREFERRED_SUBJECT_KEYS = (
    "name",
    "target_name",
    "binary",
    "logical_name",
    "plugin",
    "kind",
    "path",
)
_KV_LABEL_RE = re.compile(r"^[A-Za-z0-9_.:-]+$")


@dataclass(frozen=True)
class DiagnosticFinding:
    source: str
    code: str
    level: str
    message: str
    subject: str = ""
    details: tuple[str, ...] = ()


def load_warning_policy(path: Path | None = None) -> dict[str, Any]:
    target = path or warnings_file()
    if not target.exists():
        return dict(DEFAULT_WARNING_POLICY)
    try:
        data = load_yaml(target)
        validate_warnings_config(data, target)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ValidationError(format_config_error(exc, target)) from exc
    warnings = dict((data.get("warnings", {}) or {}))
    default_policy = dict(DEFAULT_WARNING_POLICY["warnings"])
    default_policy.update(warnings)
    return {"warnings": default_policy}


def _policy_rules(policy: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if policy is None:
        policy = load_warning_policy()
    warnings = dict((policy.get("warnings", {}) or {}))
    if "default" not in warnings:
        warnings["default"] = DEFAULT_WARNING_POLICY["warnings"]["default"]
    return warnings


def warning_level_for(
    source: str, code: str, policy: Mapping[str, Any] | None = None
) -> str:
    warnings = _policy_rules(policy)
    source_rules = warnings.get(source, {})
    if isinstance(source_rules, Mapping) and code in source_rules:
        return str(source_rules[code]).strip().lower() or "warning"
    return str(warnings.get("default", "warning")).strip().lower() or "warning"


def is_actionable_level(level: str) -> bool:
    return str(level).strip().lower() in {"warning", "error"}


def _first_string(value: Any) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return ""


def _subject_for_item(
    source: str, item: Mapping[str, Any], subject_key: str = "name"
) -> str:
    candidate = _first_string(item.get(subject_key))
    if candidate:
        return candidate
    for key in _PREFERRED_SUBJECT_KEYS:
        candidate = _first_string(item.get(key))
        if candidate:
            return candidate
    return source


def _compact_mapping_text(item: Mapping[str, Any]) -> str:
    parts: list[str] = []
    for key, value in item.items():
        if isinstance(value, (dict, list, tuple, set)) or value is None:
            continue
        text = str(value).strip()
        if not text:
            continue
        label = str(key).strip()
        if _KV_LABEL_RE.match(label):
            parts.append(f"{label}={text}")
        else:
            parts.append(text)
    return ", ".join(parts)


def _problem_code(source: str, problem: str) -> str:
    normalized = problem.strip().lower()
    if source == "binary":
        if normalized == "missing binary file":
            return "missing_binary_file"
        if normalized == "binary is not executable":
            return "binary_not_executable"
        if normalized == "completion metadata exists but file is missing":
            return "completion_metadata_missing_file"
        if normalized == "command shadows or is shadowed by another managed entry":
            return "shadowed_binary"
    if source == "completion":
        if normalized == "missing completion file":
            return "missing_completion_file"
        if normalized == "missing #compdef header":
            return "missing_compdef_header"
        if normalized == "compdef header does not include target_name":
            return "compdef_missing_target_name"
    if source == "alias":
        if normalized == "invalid alias name":
            return "invalid_alias_name"
        if normalized == "duplicate alias name":
            return "duplicate_alias_name"
    if source == "env":
        if normalized == "invalid variable name":
            return "invalid_variable_name"
        if normalized == "missing secret value":
            return "missing_secret_value"
        if normalized == "secret-looking variable stored in plaintext manifest":
            return "secret_looks_plaintext"
        if normalized == "duplicate env name":
            return "duplicate_env_name"
    if source == "function":
        if normalized == "invalid function name":
            return "invalid_function_name"
        if normalized == "empty function body":
            return "empty_function_body"
        if normalized == "duplicate function name":
            return "duplicate_function_name"
    if source == "tool":
        if normalized.startswith("missing command:"):
            return "missing_command"
        if normalized == "missing install command":
            return "missing_install_command"
        if normalized == "missing update command":
            return "missing_update_command"
        if normalized == "missing uninstall command":
            return "missing_uninstall_command"
        if normalized == "eval init does not use smart_eval":
            return "eval_without_smartcache"
    if source == "zsh":
        patterns = [
            (
                r"^generated context file is missing for ",
                "missing_generated_context_file",
            ),
            (
                r"^generated shell references missing managed target: ",
                "missing_managed_target",
            ),
            (
                r"^~/.zshrc does not contain the dotcli managed hook$",
                "missing_managed_hook",
            ),
            (
                r"^~/.zshrc contains a stale dotcli hook; run `dotcli zsh hook install`$",
                "stale_managed_hook",
            ),
            (
                r"^dotcli completion file is missing at ",
                "missing_dotcli_completion_file",
            ),
            (r"^~/.zshrc does not appear to run compinit$", "missing_compinit"),
            (
                r"^context .* is expected to keep completions minimal by default$",
                "root_context_completion_minimal",
            ),
        ]
        for pattern, code in patterns:
            if re.match(pattern, problem):
                return code
    slug = re.sub(r"[^a-z0-9]+", "_", normalized).strip("_")
    return slug or "generic"


def _render_message(
    source: str, subject: str, problem: str, item: Mapping[str, Any] | None = None
) -> str:
    if source == "zsh":
        return problem
    if source == "tool" and problem.startswith("missing command:"):
        command = problem.split(":", 1)[1].strip()
        return (
            f"{subject}: missing command {command}"
            if subject
            else f"missing command {command}"
        )
    if item is not None and _first_string(item.get("message")):
        return problem
    if subject and subject != source:
        return f"{subject}: {problem}"
    if item:
        compact = _compact_mapping_text(item)
        if compact:
            return f"{source}: {compact}"
    return problem


def findings_from_items(
    source: str,
    items: Iterable[Any],
    *,
    subject_key: str = "name",
    policy: Mapping[str, Any] | None = None,
) -> list[DiagnosticFinding]:
    findings: list[DiagnosticFinding] = []
    for item in items or []:
        if isinstance(item, DiagnosticFinding):
            findings.append(item)
            continue
        if isinstance(item, str):
            problem = item.strip()
            if not problem:
                continue
            code = _problem_code(source, problem)
            level = warning_level_for(source, code, policy)
            findings.append(
                DiagnosticFinding(
                    source=source, code=code, level=level, message=problem, subject=""
                )
            )
            continue
        if isinstance(item, Mapping):
            message = _first_string(item.get("message")) or _first_string(
                item.get("problem")
            )
            problems = item.get("problems")
            subject = _subject_for_item(source, item, subject_key=subject_key)
            if message:
                code = _problem_code(source, message)
                level = warning_level_for(source, code, policy)
                findings.append(
                    DiagnosticFinding(
                        source=source,
                        code=code,
                        level=level,
                        message=_render_message(source, subject, message, item),
                        subject=subject,
                    )
                )
                continue
            if isinstance(problems, Iterable) and not isinstance(
                problems, (str, bytes)
            ):
                for problem in problems:
                    problem_text = _first_string(problem) or str(problem).strip()
                    if not problem_text:
                        continue
                    code = _problem_code(source, problem_text)
                    level = warning_level_for(source, code, policy)
                    findings.append(
                        DiagnosticFinding(
                            source=source,
                            code=code,
                            level=level,
                            message=_render_message(
                                source, subject, problem_text, item
                            ),
                            subject=subject,
                            details=(problem_text,),
                        )
                    )
                continue
            compact = _compact_mapping_text(item)
            if compact:
                code = "generic"
                level = warning_level_for(source, code, policy)
                findings.append(
                    DiagnosticFinding(
                        source=source,
                        code=code,
                        level=level,
                        message=f"{source}: {compact}",
                        subject=subject,
                        details=(compact,),
                    )
                )
            continue
        text = str(item).strip()
        if text:
            code = _problem_code(source, text)
            level = warning_level_for(source, code, policy)
            findings.append(
                DiagnosticFinding(
                    source=source, code=code, level=level, message=text, subject=""
                )
            )
    return findings


def messages_from_findings(findings: Iterable[DiagnosticFinding]) -> list[str]:
    return [finding.message for finding in findings if finding.message.strip()]


def warning_findings(
    findings: Iterable[DiagnosticFinding], *, policy: Mapping[str, Any] | None = None
) -> list[DiagnosticFinding]:
    result: list[DiagnosticFinding] = []
    for finding in findings:
        level = warning_level_for(finding.source, finding.code, policy)
        if level in {"warning", "error"}:
            result.append(
                DiagnosticFinding(
                    source=finding.source,
                    code=finding.code,
                    level=level,
                    message=finding.message,
                    subject=finding.subject,
                    details=finding.details,
                )
            )
    return result
