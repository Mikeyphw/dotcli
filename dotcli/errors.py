"""Application error types for stable CLI and Web behavior."""

from __future__ import annotations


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
