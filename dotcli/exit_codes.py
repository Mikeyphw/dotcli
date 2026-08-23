"""Stable process exit codes for the CLI boundary."""

from __future__ import annotations

from .errors import (
    DotcliError,
    ExternalServiceError,
    NotFoundError,
    PermissionError,
    ValidationError,
)

SUCCESS = 0
GENERAL_ERROR = 1
VALIDATION_ERROR = 2
NOT_FOUND = 3
PERMISSION_DENIED = 4
EXTERNAL_SERVICE_ERROR = 5
INTERRUPTED = 130


def map_exception_to_exit_code(error: BaseException) -> int:
    """Return a stable exit code for a known application exception."""
    if isinstance(error, ValidationError):
        return VALIDATION_ERROR
    if isinstance(error, NotFoundError):
        return NOT_FOUND
    if isinstance(error, PermissionError):
        return PERMISSION_DENIED
    if isinstance(error, ExternalServiceError):
        return EXTERNAL_SERVICE_ERROR
    if isinstance(error, DotcliError):
        return GENERAL_ERROR
    return GENERAL_ERROR
