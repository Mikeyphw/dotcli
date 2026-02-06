"""
Paths module for dotfile build system.

This module centralizes all path-related variables and functions.
"""

from pathlib import Path
import os


# Base paths
DOTCLI_DIR = Path(__file__).parent.parent
DOTFILES_DIR = Path(os.environ.get('DOTFILES', DOTCLI_DIR / 'dotfiles'))
HOME_DIR = Path.home()

# Configurable variables
COMMON_ENV_DIR = ".common-env"
COMPLETIONS_COMMON_DIR = ".completions/common"
COMPLETIONS_SPECIFIC_DIR = ".completions/specific"
CONFIG_FILE_NAME = os.environ.get('DOTCLI_CONFIG_FILE', 'dotclirc.json')


# Dynamic path functions
def state_file():
    """Return the path to the state file."""
    return HOME_DIR / '.state.json'


def config_file():
    """Return the path to the config file."""
    return DOTFILES_DIR /'bin'/ CONFIG_FILE_NAME


def common_dir():
    """Return the path to the common directory."""
    return DOTFILES_DIR / 'common'


def host_dir( host):
    """Return the path to the host-specific directory."""
    return DOTFILES_DIR / host


def hosts_json():
    """Return the path to the hosts.json file."""
    return DOTFILES_DIR /'bin'/'hosts.json'


def sourcing_dir(host):
    """Return the path to the sourcing directory."""
    return DOTFILES_DIR / host


def sourcing_file(sourcing_dir):
    """Return the path to the sourcing.sh file."""
    return sourcing_dir / 'sourcing.sh'


def backup_dir( timestamp):
    """Return the path to the backup directory."""
    return HOME_DIR / '.dotfiles_backups' / timestamp


def zsh_config():
    """Return the path to the zsh-config.sh file."""
    return DOTFILES_DIR / 'common' / 'zsh-config.sh'


def tracking_dir():
    """Return the path to the tracking directory."""
    return HOME_DIR / '.config' / 'dotfiles'
