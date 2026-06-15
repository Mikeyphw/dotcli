"""
Paths module for dotfile build system.

This module centralizes all path-related variables and functions.
"""

from __future__ import annotations

import os
from pathlib import Path


DOTCLI_DIR = Path(__file__).parent.parent
DOTFILES_DIR = Path(os.environ.get("DOTFILES", DOTCLI_DIR / "dotfiles"))
HOME_DIR = Path.home()

COMMON_ENV_DIR = ".common-env"
COMPLETIONS_COMMON_DIR = ".completions/common"
COMPLETIONS_SPECIFIC_DIR = ".completions/specific"
CONFIG_FILE_NAME = os.environ.get("DOTCLI_CONFIG_FILE", "dotclirc.yaml")


def state_file() -> Path:
    """Return the path to the state file."""
    return HOME_DIR / ".state.json"


def config_file() -> Path:
    """Return the path to the active YAML config file."""
    return DOTFILES_DIR / "bin" / CONFIG_FILE_NAME


def legacy_config_files() -> list[Path]:
    """Return legacy config paths that can be auto-migrated to YAML."""
    return [
        DOTFILES_DIR / "bin" / "dotclirc.json",
        DOTFILES_DIR / "bin" / "dotclirc.json5",
    ]


def common_dir() -> Path:
    """Return the path to the common directory."""
    return DOTFILES_DIR / "common"


def host_dir(host: str) -> Path:
    """Return the path to the host-specific directory."""
    return DOTFILES_DIR / host


def hosts_file() -> Path:
    """Return the path to the hosts YAML file."""
    return DOTFILES_DIR / "bin" / "hosts.yaml"


def legacy_hosts_files() -> list[Path]:
    """Return legacy hosts paths that can be auto-migrated to YAML."""
    return [
        DOTFILES_DIR / "bin" / "hosts.json",
        DOTFILES_DIR / "bin" / "hosts.json5",
    ]


def hosts_json() -> Path:
    """Backward compatible alias for the hosts file path."""
    return hosts_file()


def dotignore_file() -> Path:
    """Return the path to the ignore YAML file."""
    return DOTFILES_DIR / ".dotignore.yaml"


def legacy_dotignore_files() -> list[Path]:
    """Return legacy ignore paths that can be auto-migrated to YAML."""
    return [
        DOTFILES_DIR / ".dotignore.json",
        DOTFILES_DIR / ".dotignore.json5",
    ]


def sourcing_dir(host: str) -> Path:
    """Return the path to the sourcing directory."""
    return DOTFILES_DIR / host


def sourcing_file(base_dir: Path) -> Path:
    """Return the path to the sourcing.sh file."""
    return base_dir / "sourcing.sh"


def backup_dir(timestamp: str) -> Path:
    """Return the path to the backup directory."""
    return HOME_DIR / ".dotfiles_backups" / timestamp


def zsh_config() -> Path:
    """Return the path to the zsh-config.sh file."""
    return DOTFILES_DIR / "common" / "zsh-config.sh"


def tracking_dir() -> Path:
    """Return the path to the tracking directory."""
    return HOME_DIR / ".config" / "dotfiles"


def zsh_plugins_file() -> Path:
    """Return the YAML manifest path for zsh/zinit plugins."""
    return DOTFILES_DIR / "bin" / "zsh_plugins.yaml"


def tools_file() -> Path:
    """Return the YAML manifest path for shell tools."""
    return DOTFILES_DIR / "bin" / "tools.yaml"


def binaries_file() -> Path:
    """Return the YAML manifest path for managed repo binaries."""
    return DOTFILES_DIR / "bin" / "binaries.yaml"


def completions_file() -> Path:
    """Return the YAML manifest path for managed shell completions."""
    return DOTFILES_DIR / "bin" / "completions.yaml"


def aliases_file() -> Path:
    """Return the YAML manifest path for managed shell aliases."""
    return DOTFILES_DIR / "bin" / "aliases.yaml"


def env_file() -> Path:
    """Return the YAML manifest path for managed shell environment entries."""
    return DOTFILES_DIR / "bin" / "env.yaml"


def functions_file() -> Path:
    """Return the YAML manifest path for managed shell functions."""
    return DOTFILES_DIR / "bin" / "functions.yaml"


def warnings_file() -> Path:
    """Return the YAML manifest path for warning-policy rules."""
    return DOTFILES_DIR / "bin" / "warnings.yaml"


def env_secrets_file() -> Path:
    """Return the encrypted YAML manifest path for secret-backed env values."""
    return DOTFILES_DIR / "bin" / "env.secrets.yaml.openssl"


def generated_shell_dir() -> Path:
    """Return the directory for generated shell artifacts."""
    return HOME_DIR / ".config" / "dotcli" / "generated" / "zsh"


def generated_shell_file(name: str) -> Path:
    """Return a generated shell artifact path by file name."""
    return generated_shell_dir() / name


def zshrc_file() -> Path:
    """Return the path to the user zshrc file."""
    return HOME_DIR / ".zshrc"


def generated_shell_assets_dir() -> Path:
    """Return the directory for generated shell asset artifacts."""
    return HOME_DIR / ".config" / "dotcli" / "generated" / "shell-assets"
