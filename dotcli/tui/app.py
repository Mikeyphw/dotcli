from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from importlib.util import find_spec
import os
import sys
from pathlib import Path
from typing import Any, Callable

from dotcli.tui.screens import (
    BinariesScreenModel,
    CompletionsScreenModel,
    ConfigFragmentsScreenModel,
    DashboardScreenModel,
    DiagnosticsScreenModel,
    HostsScreenModel,
    OperationsScreenModel,
    ShellAssetsScreenModel,
    SymlinksScreenModel,
    ZshScreenModel,
)
from dotcli.tui.services import (
    load_binaries_state,
    load_completions_state,
    load_config_fragments_state,
    load_dashboard_state,
    load_operations_state,
    load_shell_assets_state,
    load_tools_state,
    load_zsh_state,
)


@dataclass(frozen=True)
class TuiBootstrap:
    framework: str | None
    available: bool
    message: str
    source_path: str | None = None


def _candidate_source_paths() -> list[Path]:
    candidates: list[Path] = []
    for env_name in ("DOTCLI_MIKOMN_SRC", "MIKOMN_SRC"):
        raw = os.environ.get(env_name)
        if raw:
            candidates.append(Path(raw).expanduser())
    return candidates


def _install_mikomn_source_path() -> str | None:
    for candidate in _candidate_source_paths():
        src = candidate / "src"
        root = src if src.exists() else candidate
        if not root.exists():
            continue
        if (root / "mikomn_tui").exists() and str(root) not in sys.path:
            sys.path.insert(0, str(root))
            return str(root)
    return None


def detect_tui_runtime() -> TuiBootstrap:
    source_path: str | None = None

    has_textual = find_spec("textual") is not None
    has_mikomn_tui = find_spec("mikomn_tui") is not None
    has_mikomn_core = find_spec("mikomn_core") is not None

    if not (has_mikomn_tui and has_mikomn_core):
        source_path = _install_mikomn_source_path()
        has_mikomn_tui = find_spec("mikomn_tui") is not None
        has_mikomn_core = find_spec("mikomn_core") is not None

    if has_textual and has_mikomn_tui and has_mikomn_core:
        message = "mikomn/textual runtime available via installed dependencies"
        if source_path:
            message += f" (developer source fallback: {source_path})"
        return TuiBootstrap("mikomn", True, message, source_path)

    return TuiBootstrap(
        None,
        False,
        "TUI dependencies are not installed. Install `textual` and `mikomn[tui]` as pip dependencies. "
        "A source checkout is supported only as an explicit developer fallback via DOTCLI_MIKOMN_SRC.",
        source_path,
    )


def build_dashboard_model(host: str | None = None, context: str | None = None) -> DashboardScreenModel:
    return DashboardScreenModel.from_state(load_dashboard_state(host, context))


def build_hosts_model(host: str | None = None, context: str | None = None) -> HostsScreenModel:
    state = load_dashboard_state(host, context)
    return HostsScreenModel.from_state(
        state["hosts_state"],
        diagnostics_count=len(state.get("diagnostics", [])),
    )


def build_config_fragments_model(host: str | None = None) -> ConfigFragmentsScreenModel:
    return ConfigFragmentsScreenModel.from_state(load_config_fragments_state(host))


def build_symlinks_model(host: str | None = None, context: str | None = None) -> SymlinksScreenModel:
    state = load_dashboard_state(host, context)
    return SymlinksScreenModel.from_state(
        state["symlink_state"],
        diagnostics_count=len(state.get("diagnostics", [])),
    )


def build_binaries_model() -> BinariesScreenModel:
    return BinariesScreenModel.from_state(load_binaries_state())


def build_completions_model() -> CompletionsScreenModel:
    return CompletionsScreenModel.from_state(load_completions_state())


def build_shell_assets_model(host: str | None = None, context: str | None = None) -> ShellAssetsScreenModel:
    return ShellAssetsScreenModel.from_state(load_shell_assets_state(host, context))


def build_zsh_model(host: str | None = None, context: str | None = None) -> ZshScreenModel:
    return ZshScreenModel.from_state(load_zsh_state(host, context))


def build_operations_model(host: str | None = None) -> OperationsScreenModel:
    return OperationsScreenModel.from_state(load_operations_state(host))


def build_tools_model(host: str | None = None, context: str | None = None):
    from dotcli.tui.screens import ToolsScreenModel

    return ToolsScreenModel.from_state(load_tools_state(host, context))


def build_diagnostics_model(host: str | None = None, context: str | None = None) -> DiagnosticsScreenModel:
    state = load_dashboard_state(host, context)
    return DiagnosticsScreenModel.from_state(state["diagnostics_state"])


def _load_app_factory() -> Callable[..., Any]:
    module = import_module("dotcli.tui.shell")
    return getattr(module, "build_dotcli_tui_app")


def create_tui_app(host: str | None = None, context: str | None = None) -> Any:
    bootstrap = detect_tui_runtime()
    if not bootstrap.available:
        raise RuntimeError(bootstrap.message)
    factory = _load_app_factory()
    return factory(host=host, context=context)


def create_app(host: str | None = None, context: str | None = None) -> dict[str, Any]:
    bootstrap = detect_tui_runtime()
    return {
        "bootstrap": bootstrap,
        "dashboard": build_dashboard_model(host, context),
        "hosts": build_hosts_model(host, context),
        "config_fragments": build_config_fragments_model(host),
        "symlinks": build_symlinks_model(host, context),
        "binaries": build_binaries_model(),
        "completions": build_completions_model(),
        "shell_assets": build_shell_assets_model(host, context),
        "zsh": build_zsh_model(host, context),
        "tools": build_tools_model(host, context),
        "operations": build_operations_model(host),
        "diagnostics": build_diagnostics_model(host, context),
        "available_pages": [
            "dashboard",
            "hosts",
            "config-fragments",
            "tools",
            "symlinks",
            "binaries",
            "completions",
            "shell-assets",
            "zsh",
            "operations",
            "diagnostics",
        ],
    }


def run_tui(host: str | None = None, context: str | None = None) -> int:
    bootstrap = detect_tui_runtime()
    if not bootstrap.available:
        print(bootstrap.message)
        return 2

    try:
        app = create_tui_app(host=host, context=context)
    except Exception as exc:
        print(f"Failed to start dotcli TUI: {exc}")
        return 2

    app.run()
    return 0
