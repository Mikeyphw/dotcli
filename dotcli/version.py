"""Single runtime version source for CLI, Web, and package metadata."""

from __future__ import annotations

from importlib import metadata

__version__ = "0.1.0"


def get_version(distribution: str = "dotcli") -> str:
    """Return the installed package version, falling back to the source value."""
    try:
        return metadata.version(distribution)
    except metadata.PackageNotFoundError:
        return __version__
