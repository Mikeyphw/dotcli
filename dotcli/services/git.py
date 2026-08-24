"""Service boundary for git orchestration."""

from __future__ import annotations

import builtins
import subprocess
from typing import Any, Callable, TypeVar

from dotcli import git as legacy_git
from dotcli.errors import (
    ExternalServiceError,
    NotFoundError,
    PermissionError,
    ValidationError,
)

T = TypeVar("T")


def _require_success(value: T, operation: str) -> T:
    if value is False:
        raise ExternalServiceError(f"{operation} failed")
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
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def git_push(*, dry_run: bool = False, verbose: bool = False, auto_add: bool = False):
    return _require_success(
        _map_legacy_errors(
            legacy_git.git_push, dry_run=dry_run, verbose=verbose, auto_add=auto_add
        ),
        "git push",
    )


def git_pull(*, dry_run: bool = False, verbose: bool = False):
    return _require_success(
        _map_legacy_errors(legacy_git.git_pull, dry_run=dry_run, verbose=verbose),
        "git pull",
    )


def git_status(*, dry_run: bool = False, verbose: bool = False):
    return _require_success(
        _map_legacy_errors(legacy_git.git_status, dry_run=dry_run, verbose=verbose),
        "git status",
    )


def resolve_conflicts(*, dry_run: bool = False, verbose: bool = False):
    return _require_success(
        _map_legacy_errors(
            legacy_git.resolve_conflicts, dry_run=dry_run, verbose=verbose
        ),
        "git conflict resolution",
    )
