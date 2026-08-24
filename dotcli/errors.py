"""Application error types for stable CLI and Web behavior."""

from __future__ import annotations

import builtins
import subprocess


class DotcliError(Exception):
    """Base class for domain and application errors."""


class ValidationError(DotcliError):
    """Raised when user input or config shape is invalid."""


class NotFoundError(DotcliError):
    """Raised when an expected resource does not exist."""


class PermissionError(DotcliError):
    """Raised when an action lacks required permissions."""


class ExternalServiceError(DotcliError):
    """Raised when a subprocess or external system call fails."""


def translate_legacy_error(error: Exception) -> Exception:
    """Translate known legacy runtime failures without hiding programming errors."""
    if isinstance(error, DotcliError):
        return error
    if isinstance(error, FileNotFoundError):
        return NotFoundError(str(error))
    if isinstance(error, builtins.PermissionError):
        return PermissionError(str(error))
    if isinstance(error, subprocess.CalledProcessError):
        return ExternalServiceError(str(error))
    if isinstance(error, ValueError):
        return ValidationError(str(error))
    if isinstance(error, (OSError, RuntimeError)):
        return ExternalServiceError(str(error))
    return error
