"""
Paths module for dotfile build system.

This module centralizes all path-related variables and functions.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from dotcli.runtime_context import current_runtime, runtime_path

from .invariants import (
    validate_config_filename,
    validate_host_id,
    validate_name_component,
)

PACKAGE_PARENT = Path(__file__).resolve().parent.parent
HOME_DIR = Path.home()


def repository_root(*, require: bool = False) -> Path:
    """Return the managed Dotcli repository root or fail clearly when required."""
    active = current_runtime()
    if active is not None:
        root = active.repository
        if require and not (root / "dotfiles").is_dir():
            raise RuntimeError("Dotcli managed repository was not found.")
        return root
    configured = os.environ.get("DOTCLI_REPO_ROOT", "").strip()
    if configured:
        root = Path(configured).expanduser().resolve(strict=False)
    else:
        configured_dotfiles = os.environ.get("DOTFILES", "").strip()
        if configured_dotfiles:
            root = Path(configured_dotfiles).expanduser().resolve(strict=False).parent
        else:
            root = PACKAGE_PARENT
    if require and not (root / "dotfiles").is_dir():
        raise RuntimeError(
            "Dotcli managed repository was not found. Set DOTCLI_REPO_ROOT to the "
            "repository root or DOTFILES to its dotfiles directory."
        )
    return root


DOTCLI_DIR = repository_root()
DOTFILES_DIR = Path(
    os.environ.get("DOTFILES", str(DOTCLI_DIR / "dotfiles"))
).expanduser()

COMMON_ENV_DIR = ".common-env"
COMPLETIONS_COMMON_DIR = ".completions/common"
COMPLETIONS_SPECIFIC_DIR = ".completions/specific"


def _configured_config_file_name() -> str:
    return validate_config_filename(
        os.environ.get("DOTCLI_CONFIG_FILE", "dotclirc.yaml"),
        "DOTCLI_CONFIG_FILE",
    )


CONFIG_FILE_NAME = _configured_config_file_name()


def state_root(home: Path | None = None) -> Path:
    """Return Dotcli's XDG state root without creating it."""
    active = current_runtime()
    if active is not None:
        return active.state
    configured = os.environ.get("XDG_STATE_HOME", "").strip()
    if configured:
        return Path(configured).expanduser() / "dotcli"
    return (home or runtime_path("home", HOME_DIR)) / ".local" / "state" / "dotcli"


def legacy_state_file(home: Path | None = None) -> Path:
    """Return the pre-OV02 global builder state path."""
    return (home or runtime_path("home", HOME_DIR)) / ".state.json"


def _state_repo_key(dotfiles_dir: Path) -> str:
    repo = Path(dotfiles_dir).expanduser().resolve(strict=False)
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", repo.name).strip("-._") or "dotfiles"
    digest = hashlib.sha256(os.fsencode(str(repo))).hexdigest()[:16]
    return f"{slug}-{digest}"


def state_file(dotfiles_dir: Path | None = None, *, home: Path | None = None) -> Path:
    """Return the per-repository namespaced builder state path."""
    repo = Path(dotfiles_dir or runtime_path("dotfiles", DOTFILES_DIR))
    active = current_runtime()
    if active is not None:
        from .state_storage import context_directory

        # Cache identity includes the effective configuration and home. A
        # foreign explicit repo is never silently assigned to this context.
        if repo.resolve() != active.dotfiles or (
            home is not None and Path(home).resolve() != active.home
        ):
            raise ValueError("Builder state does not belong to the active runtime")
        path = context_directory(active, "builder") / "state.json"
        if os.path.lexists(path):
            import stat

            info = path.lstat()
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or info.st_nlink != 1
                or stat.S_IMODE(info.st_mode) & 0o077
            ):
                raise PermissionError("Unsafe namespaced builder cache")
        return path
    return state_root(home) / "builder" / f"{_state_repo_key(repo)}.json"


def config_file() -> Path:
    """Return the path to the active YAML config file."""
    return (
        runtime_path("dotfiles", DOTFILES_DIR)
        / "bin"
        / runtime_path("config_filename", CONFIG_FILE_NAME)
    )


def legacy_config_files() -> list[Path]:
    """Return legacy config paths that can be auto-migrated to YAML."""
    return [
        runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "dotclirc.json",
        runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "dotclirc.json5",
    ]


def common_dir() -> Path:
    """Return the path to the common directory."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "common"


def host_dir(host: str) -> Path:
    """Return the path to the host-specific directory."""
    return runtime_path("dotfiles", DOTFILES_DIR) / validate_host_id(host)


def hosts_file() -> Path:
    """Return the path to the hosts YAML file."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "hosts.yaml"


def legacy_hosts_files() -> list[Path]:
    """Return legacy hosts paths that can be auto-migrated to YAML."""
    return [
        runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "hosts.json",
        runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "hosts.json5",
    ]


def hosts_json() -> Path:
    """Backward compatible alias for the hosts file path."""
    return hosts_file()


def dotignore_file() -> Path:
    """Return the path to the ignore YAML file."""
    return runtime_path("dotfiles", DOTFILES_DIR) / ".dotignore.yaml"


def legacy_dotignore_files() -> list[Path]:
    """Return legacy ignore paths that can be auto-migrated to YAML."""
    return [
        runtime_path("dotfiles", DOTFILES_DIR) / ".dotignore.json",
        runtime_path("dotfiles", DOTFILES_DIR) / ".dotignore.json5",
    ]


def sourcing_dir(host: str) -> Path:
    """Return the path to the sourcing directory."""
    return runtime_path("dotfiles", DOTFILES_DIR) / validate_host_id(host)


def sourcing_file(base_dir: Path) -> Path:
    """Return the path to the sourcing.sh file."""
    return base_dir / "sourcing.sh"


def backup_dir(timestamp: str) -> Path:
    """Return the path to the backup directory."""
    return runtime_path("home", HOME_DIR) / ".dotfiles_backups" / timestamp


def zsh_config() -> Path:
    """Return the path to the zsh-config.sh file."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "common" / "zsh-config.sh"


def tracking_dir() -> Path:
    """Return the path to the tracking directory."""
    return runtime_path("home", HOME_DIR) / ".config" / "dotfiles"


def zsh_plugins_file() -> Path:
    """Return the YAML manifest path for zsh/zinit plugins."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "zsh_plugins.yaml"


def tools_file() -> Path:
    """Return the YAML manifest path for shell tools."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "tools.yaml"


def binaries_file() -> Path:
    """Return the YAML manifest path for managed repo binaries."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "binaries.yaml"


def completions_file() -> Path:
    """Return the YAML manifest path for managed shell completions."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "completions.yaml"


def aliases_file() -> Path:
    """Return the YAML manifest path for managed shell aliases."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "aliases.yaml"


def env_file() -> Path:
    """Return the YAML manifest path for managed shell environment entries."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "env.yaml"


def functions_file() -> Path:
    """Return the YAML manifest path for managed shell functions."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "functions.yaml"


def warnings_file() -> Path:
    """Return the YAML manifest path for warning-policy rules."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "warnings.yaml"


def env_secrets_file() -> Path:
    """Return the encrypted YAML manifest path for secret-backed env values."""
    return runtime_path("dotfiles", DOTFILES_DIR) / "bin" / "env.secrets.yaml.openssl"


def generated_shell_dir() -> Path:
    """Return the directory for generated shell artifacts."""
    return runtime_path("home", HOME_DIR) / ".config" / "dotcli" / "generated" / "zsh"


def generated_shell_file(name: str) -> Path:
    """Return a generated shell artifact path by safe file name."""
    return generated_shell_dir() / validate_name_component(name, "generated shell file")


def zshrc_file() -> Path:
    """Return the path to the user zshrc file."""
    return runtime_path("home", HOME_DIR) / ".zshrc"


def generated_shell_assets_dir() -> Path:
    """Return the directory for generated shell asset artifacts."""
    return (
        runtime_path("home", HOME_DIR)
        / ".config"
        / "dotcli"
        / "generated"
        / "shell-assets"
    )
