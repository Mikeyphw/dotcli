"""Bounded, non-deleting rsync policy shared by CLI and Web.

The receiving shell checks the destination before starting native rsync.
This is not a distributed lock against an unrelated concurrent writer.
"""

from __future__ import annotations

import shlex
from pathlib import Path

from .errors import ValidationError
from .secret_store import read_ciphertext, store_format

# Fixed basename exclusions apply at any depth. Generated data and legacy
# plaintext secret files are excluded only at their known managed locations.
EXCLUSIONS = (
    ".git",
    ".ssh",
    ".gnupg",
    "/.config/dotcli/generated/***",
    "/.local/state/dotcli/***",
    "/bin/env.secrets.yaml",
    "/bin/env.secrets.json",
    "/bin/env.secrets.json5",
)


def validate_source(source: Path, home: Path, *, state: Path | None = None) -> Path:
    source = Path(source)
    if (
        not source.is_absolute()
        or source != source.resolve()
        or not source.is_dir()
        or Path(home).resolve().is_relative_to(source)
        or (state is not None and Path(state).resolve().is_relative_to(source))
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in str(source))
    ):
        raise ValidationError(
            "Unsafe rsync source; expected a bounded real dotfiles directory."
        )
    # Preserve the established encrypted-store sync route, but never copy a
    # plaintext file masquerading as that store. A symbolic bin directory is
    # not a native regular-file tree and must not be followed for this check.
    directory = source / "bin"
    if directory.is_symlink():
        raise ValidationError("Unsafe rsync configuration directory.")
    try:
        store_format(read_ciphertext(directory / "env.secrets.yaml.openssl"))
    except (OSError, ValueError) as exc:
        raise ValidationError("Unsafe rsync secret-store input.") from exc
    return source


def remote_home(value: object) -> str:
    """Validate an explicit physical home; no shell expansion or globbing."""
    if not isinstance(value, str) or not value.startswith("/"):
        raise ValidationError("Rsync home must be an absolute directory.")
    home = value.rstrip("/")
    if (
        not home
        or any(part in ("", ".", "..") for part in home[1:].split("/"))
        or any(ord(ch) < 32 or ord(ch) == 127 or ch in "\\*?[]" for ch in home)
    ):
        raise ValidationError("Unsafe rsync home directory.")
    return home


def receiver_route(home: str | None) -> tuple[str, str]:
    """Return the protected destination argument and remote server command.

    Protected args do not expand a leading tilde. For the default home, use a
    relative destination only after the server shell enters its checked HOME.
    The explicit path is separately bound to the same checked directory.
    """
    destination = f"{home}/.dotfiles" if home is not None else ".dotfiles"
    assignment = shlex.quote(home) if home is not None else '"${HOME-}"'
    script = (
        f"home={assignment}; "
        "refuse() { printf '%s\\n' 'DotCLI: unsafe rsync destination' >&2; exit 73; }; "
        "case \"$home\" in /|''|*//*|*/./*|*/../*|*/.|*/..|*/) refuse;; /*) ;; *) refuse;; esac; "
        'p=$home; while [ "$p" != / ]; do '
        '[ -d "$p" ] && [ ! -L "$p" ] || refuse; '
        'p=${p%/*}; [ -n "$p" ] || p=/; done; '
        'cd "$home" || refuse; '
        "[ ! -L .dotfiles ] || refuse; "
        "if [ -e .dotfiles ]; then [ -d .dotfiles ] || refuse; "
        # An existing hard link can receive metadata in place even without
        # --inplace. Refuse rather than risk changing an alias outside the root.
        "bad=$(find .dotfiles \\( -name .git -o -name .ssh -o -name .gnupg \\) "
        "-prune -o ! -type d -links +1 -print -quit) || refuse; "
        '[ -z "$bad" ] || refuse; fi; '
        'exec rsync "$@"'
    )
    return destination, "sh -c " + shlex.quote(script) + " dotcli-rsync"


def transfer_options(home: str | None) -> tuple[str, list[str]]:
    destination, server = receiver_route(home)
    options = [
        "--protect-args",
        "--safe-links",
        "--one-file-system",
        "--no-owner",
        "--no-group",
        "--no-devices",
        "--no-specials",
        "--chmod=ug-s,o-t",
        "--itemize-changes",
        "--rsync-path=" + server,
    ]
    options.extend("--exclude=" + pattern for pattern in EXCLUSIONS)
    return destination, options
