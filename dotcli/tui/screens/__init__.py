"""TUI screens."""

from .binaries import BinariesScreenModel
from .completions import CompletionsScreenModel
from .config_fragments import ConfigFragmentsScreenModel
from .dashboard import DashboardScreenModel
from .diagnostics import DiagnosticsScreenModel
from .hosts import HostsScreenModel
from .operations import OperationsScreenModel
from .shell_assets import ShellAssetsScreenModel
from .symlinks import SymlinksScreenModel
from .tools import ToolsScreenModel
from .zsh import ZshScreenModel

__all__ = [
    "BinariesScreenModel",
    "CompletionsScreenModel",
    "ConfigFragmentsScreenModel",
    "DashboardScreenModel",
    "DiagnosticsScreenModel",
    "HostsScreenModel",
    "OperationsScreenModel",
    "ShellAssetsScreenModel",
    "SymlinksScreenModel",
    "ToolsScreenModel",
    "ZshScreenModel",
]
