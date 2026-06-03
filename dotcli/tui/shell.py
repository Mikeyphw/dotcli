"""mikomn-backed Textual shell for dotcli."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from functools import lru_cache

from dotcli.tui.screens import DiagnosticsScreenModel, HostsScreenModel, SymlinksScreenModel, ToolsScreenModel


@lru_cache(maxsize=1)
def _services():
    from dotcli.tui import services as services_module

    return services_module


def apply_tui_symlink_plan(*args, **kwargs):
    return _services().apply_tui_symlink_plan(*args, **kwargs)


def build_dashboard_cards(*args, **kwargs):
    return _services().build_dashboard_cards(*args, **kwargs)


def load_binaries_state(*args, **kwargs):
    return _services().load_binaries_state(*args, **kwargs)


def load_completions_state(*args, **kwargs):
    return _services().load_completions_state(*args, **kwargs)


def load_config_fragments_state(*args, **kwargs):
    return _services().load_config_fragments_state(*args, **kwargs)


def load_dashboard_state(*args, **kwargs):
    return _services().load_dashboard_state(*args, **kwargs)


def load_diagnostics_state(*args, **kwargs):
    return _services().load_diagnostics_state(*args, **kwargs)


def load_hosts_state(*args, **kwargs):
    return _services().load_hosts_state(*args, **kwargs)


def load_operations_state(*args, **kwargs):
    return _services().load_operations_state(*args, **kwargs)


def load_tools_state(*args, **kwargs):
    return _services().load_tools_state(*args, **kwargs)


def load_shell_assets_state(*args, **kwargs):
    return _services().load_shell_assets_state(*args, **kwargs)


def load_zsh_state(*args, **kwargs):
    return _services().load_zsh_state(*args, **kwargs)


def normalize_tui_zsh_sources(*args, **kwargs):
    return _services().normalize_tui_zsh_sources(*args, **kwargs)


def plan_tui_symlinks(*args, **kwargs):
    return _services().plan_tui_symlinks(*args, **kwargs)


def run_tui_git_action(*args, **kwargs):
    return _services().run_tui_git_action(*args, **kwargs)


def run_tui_rsync_exec(*args, **kwargs):
    return _services().run_tui_rsync_exec(*args, **kwargs)


def run_tui_rsync_sync(*args, **kwargs):
    return _services().run_tui_rsync_sync(*args, **kwargs)


def set_tui_plugin_enabled(*args, **kwargs):
    return _services().set_tui_plugin_enabled(*args, **kwargs)


def set_tui_shell_asset_enabled(*args, **kwargs):
    return _services().set_tui_shell_asset_enabled(*args, **kwargs)


def set_tui_zsh_mode(*args, **kwargs):
    return _services().set_tui_zsh_mode(*args, **kwargs)


@dataclass(frozen=True)
class DotCliPageDefinition:
    route: str
    label: str
    icon: str
    group: str
    group_order: int
    order: int


PAGE_DEFINITIONS: tuple[DotCliPageDefinition, ...] = (
    DotCliPageDefinition("dashboard", "Dashboard", "🏠", "Overview", 0, 0),
    DotCliPageDefinition("hosts", "Hosts", "🖥️", "Inventory", 1, 0),
    DotCliPageDefinition("config-fragments", "Config Fragments", "🧩", "Config", 2, 0),
    DotCliPageDefinition("tools", "Tools", "🛠️", "Maintenance", 4, 0),
    DotCliPageDefinition("symlinks", "Symlinks", "🔗", "Actions", 3, 0),
    DotCliPageDefinition("binaries", "Binaries", "📦", "Actions", 3, 10),
    DotCliPageDefinition("completions", "Completions", "⌨️", "Actions", 3, 20),
    DotCliPageDefinition("shell-assets", "Shell Assets", "🧰", "Actions", 3, 25),
    DotCliPageDefinition("zsh", "Zsh", "🐚", "Actions", 3, 27),
    DotCliPageDefinition("operations", "Operations", "⚙️", "Actions", 3, 30),
    DotCliPageDefinition("diagnostics", "Diagnostics", "🩺", "Support", 5, 0),
)


def registered_pages() -> tuple[DotCliPageDefinition, ...]:
    return PAGE_DEFINITIONS


def registered_page_routes() -> list[str]:
    return [page.route for page in PAGE_DEFINITIONS]


try:  # pragma: no cover - exercised in environments with TUI deps installed
    from textual.app import ComposeResult
    from textual.containers import Vertical
    from textual.widgets import Static

    from mikomn_tui.base import (
        Breadcrumb,
        CommandPalette,
        ConfirmModal,
        Dashboard,
        ErrorModal,
        FilterSheet,
        HeaderIcon,
        PaneHeader,
        PageSpec,
        StatusCardData,
        StatusCards,
        SearchBar,
    )
    from mikomn_tui.base.app_shell import BaseShellTuiApp
    from mikomn_tui.base.screens.sidebar_routed import BaseSidebarRoutedScreen

    TUI_IMPORT_ERROR: Exception | None = None
except Exception as exc:  # pragma: no cover - fallback path tested instead
    BaseShellTuiApp = object  # type: ignore[assignment]
    BaseSidebarRoutedScreen = object  # type: ignore[assignment]
    CommandPalette = ConfirmModal = ErrorModal = FilterSheet = PageSpec = Any  # type: ignore[assignment]
    ComposeResult = Any  # type: ignore[assignment]
    Vertical = None  # type: ignore[assignment]
    Static = None  # type: ignore[assignment]
    TUI_IMPORT_ERROR = exc


def _require_tui() -> None:
    if TUI_IMPORT_ERROR is not None:
        raise RuntimeError(
            "mikomn/textual runtime is unavailable; install `textual` and `mikomn[tui]`."
        ) from TUI_IMPORT_ERROR


def _page_factory_map() -> dict[str, Callable[[], Any]]:
    return {
        "dashboard": lambda: DashboardPage(id="dashboard"),
        "hosts": lambda: HostsPage(id="hosts"),
        "config-fragments": lambda: ConfigFragmentsPage(id="config-fragments"),
        "tools": lambda: ToolsPage(id="tools"),
        "symlinks": lambda: SymlinksPage(id="symlinks"),
        "binaries": lambda: BinariesPage(id="binaries"),
        "completions": lambda: CompletionsPage(id="completions"),
        "shell-assets": lambda: ShellAssetsPage(id="shell-assets"),
        "zsh": lambda: ZshPage(id="zsh"),
        "operations": lambda: OperationsPage(id="operations"),
        "diagnostics": lambda: DiagnosticsPage(id="diagnostics"),
    }


def build_page_specs() -> list[Any]:
    factories = _page_factory_map()
    if TUI_IMPORT_ERROR is not None:
        return [dict(route=page.route, label=page.label, icon=page.icon) for page in PAGE_DEFINITIONS]
    return [
        PageSpec(
            route=page.route,
            label=page.label,
            icon=page.icon,
            group=page.group,
            group_order=page.group_order,
            order=page.order,
            factory=factories[page.route],
        )
        for page in PAGE_DEFINITIONS
    ]


class DotCliTuiController:
    """Dependency-light state/controller layer for the dotcli TUI."""

    def __init__(self, *, host: str | None = None, context: str | None = None) -> None:
        self.runtime_state = load_dashboard_state(host, context)
        self._host = host
        self._context = context
        self._symlink_plan: dict[str, list[Any]] | None = None
        self._pending_action: dict[str, Any] | None = None
        self.runtime_state["tools_state"] = load_tools_state(host, context)

    def _append_diagnostic(self, message: str) -> None:
        self.runtime_state["diagnostics"] = list(self.runtime_state.get("diagnostics", [])) + [message]

    def clear_diagnostics(self) -> list[str]:
        previous = list(self.runtime_state.get("diagnostics", []))
        self.runtime_state["diagnostics"] = []
        self.refresh_diagnostics_page()
        return previous

    def dismiss_diagnostic(self, index: int = -1) -> str | None:
        diagnostics = list(self.runtime_state.get("diagnostics", []))
        if not diagnostics:
            return None
        removed = diagnostics.pop(index)
        self.runtime_state["diagnostics"] = diagnostics
        self.refresh_diagnostics_page()
        return removed

    def request_confirmation(self, action: str, *, message: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        self._pending_action = {"action": action, "message": message, "payload": payload or {}}
        self.runtime_state["pending_confirmation"] = dict(self._pending_action)
        self._append_diagnostic(f"pending confirmation: {message}")
        self.refresh_diagnostics_page()
        return dict(self._pending_action)

    def cancel_pending_action(self) -> dict[str, Any] | None:
        pending = self._pending_action
        self._pending_action = None
        self.runtime_state["pending_confirmation"] = None
        if pending is not None:
            self._append_diagnostic(f"cancelled: {pending['action']}")
            self.refresh_diagnostics_page()
        return pending

    def confirm_pending_action(self) -> Any:
        pending = self._pending_action
        if pending is None:
            return None
        self._pending_action = None
        self.runtime_state["pending_confirmation"] = None
        action = str(pending.get("action", ""))
        payload = dict(pending.get("payload", {}))
        try:
            if action == "symlinks.apply":
                return self.apply_current_symlink_plan(**payload)
            if action == "rsync.sync":
                return self.run_rsync_sync(**payload)
            if action == "rsync.exec":
                return self.run_rsync_exec(**payload)
            if action == "git.action":
                return self.run_git_action(**payload)
            if action == "shell-asset.set-enabled":
                return self.set_shell_asset_enabled(**payload)
            if action == "zsh.set-mode":
                return self.set_zsh_mode(**payload)
            if action == "zsh.plugin.set-enabled":
                return self.set_plugin_enabled(**payload)
            raise ValueError(f"unsupported pending action: {action}")
        except Exception as exc:
            self._append_diagnostic(f"error: {exc}")
            self.refresh_diagnostics_page()
            return None

    def request_apply_symlink_plan(self, *, dry_run: bool = False, force: bool = False) -> dict[str, Any]:
        if self._symlink_plan is None:
            self.plan_symlinks_for_current_host()
        return self.request_confirmation(
            "symlinks.apply",
            message=f"Apply symlink plan for {self.runtime_state.get('host', 'unknown')}",
            payload={"dry_run": dry_run, "force": force},
        )

    def request_rsync_sync(self, *, dry_run: bool = False, verbose: bool = False) -> dict[str, Any]:
        host = str(self.runtime_state.get("host", "")).strip()
        return self.request_confirmation(
            "rsync.sync",
            message=f"Run rsync sync for {host}",
            payload={"dry_run": dry_run, "verbose": verbose},
        )

    def request_rsync_exec(
        self,
        command: list[str] | tuple[str, ...] | str,
        *,
        dry_run: bool = False,
        verbose: bool = False,
    ) -> dict[str, Any]:
        host = str(self.runtime_state.get("host", "")).strip()
        rendered = command if isinstance(command, str) else " ".join(str(part) for part in command)
        return self.request_confirmation(
            "rsync.exec",
            message=f"Run rsync exec on {host}: {rendered}",
            payload={"command": command, "dry_run": dry_run, "verbose": verbose},
        )

    def request_git_action(
        self,
        action: str,
        *,
        dry_run: bool = False,
        verbose: bool = False,
        auto_add: bool = False,
    ) -> dict[str, Any]:
        return self.request_confirmation(
            "git.action",
            message=f"Run git {action}",
            payload={"action": action, "dry_run": dry_run, "verbose": verbose, "auto_add": auto_add},
        )

    def refresh_hosts_page(self) -> Any:
        self.runtime_state["hosts_state"] = load_hosts_state(self.runtime_state.get("host"))
        return self.runtime_state["hosts_state"]

    def refresh_config_page(self) -> Any:
        self.runtime_state["config_state"] = load_config_fragments_state(self.runtime_state.get("host"))
        return self.runtime_state["config_state"]

    def refresh_binaries_page(self) -> Any:
        self.runtime_state["binaries_state"] = load_binaries_state()
        return self.runtime_state["binaries_state"]

    def refresh_completions_page(self) -> Any:
        self.runtime_state["completions_state"] = load_completions_state()
        return self.runtime_state["completions_state"]

    def refresh_shell_assets_page(self) -> Any:
        self.runtime_state["shell_assets_state"] = load_shell_assets_state(
            self.runtime_state.get("host"),
            self.runtime_state.get("context"),
        )
        return self.runtime_state["shell_assets_state"]

    def refresh_zsh_page(self) -> Any:
        self.runtime_state["zsh_state"] = load_zsh_state(
            self.runtime_state.get("host"),
            self.runtime_state.get("context"),
        )
        return self.runtime_state["zsh_state"]

    def refresh_diagnostics_page(self) -> Any:
        diagnostics_state = load_diagnostics_state(
            self.runtime_state.get("host"),
            self.runtime_state.get("context"),
        )
        existing = [str(message) for message in self.runtime_state.get("diagnostics", [])]
        service_messages = [str(message) for message in getattr(diagnostics_state, "messages", [])]
        merged = service_messages + [message for message in existing if message not in service_messages] if service_messages else existing
        self.runtime_state["diagnostics_state"] = type(
            "DiagnosticsPageState",
            (),
            {"messages": merged},
        )()
        self.runtime_state["diagnostics"] = merged
        return self.runtime_state["diagnostics_state"]

    def refresh_operations_page(self) -> Any:
        operations_state = load_operations_state(self.runtime_state.get("host"))
        previous = getattr(self.runtime_state.get("operations_state"), "recent_actions", [])
        self.runtime_state["operations_state"] = type(
            "OperationsPageState",
            (),
            {
                "current_host": getattr(operations_state, "current_host", self.runtime_state.get("host")),
                "rsync_available": getattr(operations_state, "rsync_available", True),
                "git_available": getattr(operations_state, "git_available", True),
                "recent_actions": list(previous),
            },
        )()
        return self.runtime_state["operations_state"]

    def refresh_tools_page(self) -> Any:
        self.runtime_state["tools_state"] = load_tools_state(
            self.runtime_state.get("host"),
            self.runtime_state.get("context"),
        )
        return self.runtime_state["tools_state"]

    def set_tool_enabled(self, name: str, enabled: bool | None = None, toggle: bool = False) -> Any:
        result = _services().zsh_service.set_tool_enabled(
            name,
            enabled=enabled,
            toggle=toggle,
            host=self.runtime_state.get("host"),
            context=self.runtime_state.get("context"),
        )
        self.refresh_tools_page()
        self._append_diagnostic(f"tool {name} updated")
        self.refresh_diagnostics_page()
        return result

    def sync_tool_init(self) -> Any:
        path = _services().zsh_service.sync_tool_init(
            self.runtime_state.get("host"),
            self.runtime_state.get("context"),
        )
        self.refresh_tools_page()
        self._append_diagnostic(f"tool init synced to {path}")
        self.refresh_diagnostics_page()
        return path

    def run_tool_lifecycle(self, name: str, action: str) -> Any:
        result = _services().zsh_service.run_tool_lifecycle(name, action)
        self.refresh_tools_page()
        self._append_diagnostic(f"tool lifecycle: {name} {action}")
        self.refresh_diagnostics_page()
        return result

    def select_host(self, host: str) -> str:
        host_name = str(host or "").strip()
        if not host_name:
            raise ValueError("host is required")
        self.runtime_state["host"] = host_name
        self.refresh_hosts_page()
        self.refresh_config_page()
        self.refresh_shell_assets_page()
        self.refresh_zsh_page()
        self.refresh_operations_page()
        self.refresh_tools_page()
        self.plan_symlinks_for_current_host(selected_host=host_name)
        return host_name

    def plan_symlinks_for_current_host(
        self,
        *,
        selected_host: str | None = None,
        all_hosts: bool = False,
    ) -> Any:
        symlink_state, plan = plan_tui_symlinks(
            host=self.runtime_state.get("host"),
            selected_host=selected_host,
            all_hosts=all_hosts,
        )
        self.runtime_state["symlink_state"] = symlink_state
        self.runtime_state["symlink_summary"] = symlink_state.summary
        self._symlink_plan = plan
        return symlink_state

    def apply_current_symlink_plan(self, *, dry_run: bool = False, force: bool = False) -> Any:
        if self._symlink_plan is None:
            self.plan_symlinks_for_current_host()
        result = apply_tui_symlink_plan(self._symlink_plan or {}, dry_run=dry_run, force=force)
        self._append_diagnostic(
            f"Symlink apply result: created={result.created}, skipped={result.skipped}, errors={result.errors}"
        )
        self.refresh_diagnostics_page()
        return result

    def set_shell_asset_enabled(self, kind: str, key_or_name: str, enabled: bool) -> Any:
        result = set_tui_shell_asset_enabled(
            kind,
            key_or_name,
            enabled,
            host=self.runtime_state.get("host"),
            context=self.runtime_state.get("context"),
        )
        self.refresh_shell_assets_page()
        self._append_diagnostic(result.summary)
        self.refresh_diagnostics_page()
        return result

    def set_zsh_mode(self, mode: str) -> Any:
        result = set_tui_zsh_mode(
            mode,
            host=self.runtime_state.get("host"),
            context=self.runtime_state.get("context"),
        )
        self.refresh_zsh_page()
        self._append_diagnostic(result.summary)
        self.refresh_diagnostics_page()
        return result

    def set_plugin_enabled(self, plugin_name: str, enabled: bool) -> Any:
        result = set_tui_plugin_enabled(
            plugin_name,
            enabled,
            host=self.runtime_state.get("host"),
            context=self.runtime_state.get("context"),
        )
        self.refresh_zsh_page()
        self._append_diagnostic(result.summary)
        self.refresh_diagnostics_page()
        return result

    def normalize_zsh_sources(self, *, write_filename_prefixes: bool = False) -> Any:
        result = normalize_tui_zsh_sources(
            write_filename_prefixes=write_filename_prefixes,
            host=self.runtime_state.get("host"),
            context=self.runtime_state.get("context"),
        )
        self.refresh_zsh_page()
        self._append_diagnostic(result.summary)
        self.refresh_diagnostics_page()
        return result

    def run_rsync_sync(self, *, dry_run: bool = False, verbose: bool = False) -> Any:
        host = str(self.runtime_state.get("host", "")).strip()
        result = run_tui_rsync_sync(host, dry_run=dry_run, verbose=verbose)
        operations_state = self.refresh_operations_page()
        operations_state.recent_actions.append(result.summary)
        self._append_diagnostic(result.summary)
        self.refresh_diagnostics_page()
        return result

    def run_rsync_exec(self, command: list[str] | tuple[str, ...] | str, *, dry_run: bool = False, verbose: bool = False) -> Any:
        host = str(self.runtime_state.get("host", "")).strip()
        result = run_tui_rsync_exec(host, command, dry_run=dry_run, verbose=verbose)
        operations_state = self.refresh_operations_page()
        operations_state.recent_actions.append(result.summary)
        self._append_diagnostic(result.summary)
        self.refresh_diagnostics_page()
        return result

    def run_git_action(self, action: str, *, dry_run: bool = False, verbose: bool = False, auto_add: bool = False) -> Any:
        result = run_tui_git_action(action, dry_run=dry_run, verbose=verbose, auto_add=auto_add)
        operations_state = self.refresh_operations_page()
        operations_state.recent_actions.append(result.summary)
        self._append_diagnostic(result.summary)
        self.refresh_diagnostics_page()
        return result

    def build_hosts_screen_model(self) -> HostsScreenModel:
        return HostsScreenModel.from_state(
            self.runtime_state.get("hosts_state"),
            diagnostics_count=len(self.runtime_state.get("diagnostics", [])),
        )

    def build_symlinks_screen_model(self) -> SymlinksScreenModel:
        return SymlinksScreenModel.from_state(
            self.runtime_state.get("symlink_state"),
            diagnostics_count=len(self.runtime_state.get("diagnostics", [])),
        )

    def build_diagnostics_screen_model(self) -> DiagnosticsScreenModel:
        return DiagnosticsScreenModel.from_state(self.runtime_state.get("diagnostics_state"))

    def build_tools_screen_model(self) -> ToolsScreenModel:
        return ToolsScreenModel.from_state(self.runtime_state.get("tools_state"))

def build_dotcli_tui_app(*, host: str | None = None, context: str | None = None, **kwargs: Any) -> Any:
    _require_tui()
    return DotCliTuiApp(host=host, context=context, **kwargs)


if TUI_IMPORT_ERROR is None:  # pragma: no cover - import-time guarded for missing deps

    class DashboardPage(BaseSidebarRoutedScreen):
        ROUTE = "dashboard"
        TITLE = "Dashboard"
        ICON = "🏠"
        GROUP = "Overview"
        GROUP_ORDER = 0
        ORDER = 0

        def compose_body(self) -> ComposeResult:
            app = getattr(self, "app", None)
            state = getattr(app, "runtime_state", {}) if app is not None else {}
            host = str(state.get("host", "unknown"))
            context = str(state.get("context", "default"))
            cards = build_dashboard_cards(state)
            routes = ", ".join(state.get("screens", []))
            overview = Dashboard(
                title="Repo Map",
                cards=cards,
                show_refresh=False,
                id="dashboard-overview",
            )
            yield Vertical(
                PaneHeader(title="Repo Map", status=f"{host} · {context}"),
                Breadcrumb(path=Path(host) / context / "overview"),
                overview,
                Static(f"Quick links: {routes}", id="dashboard-content"),
                id="dashboard-page",
            )


    class HostsPage(BaseSidebarRoutedScreen):
        ROUTE = "hosts"
        TITLE = "Hosts"
        ICON = "🖥️"
        GROUP = "Inventory"
        GROUP_ORDER = 1
        ORDER = 0

        def compose_body(self) -> ComposeResult:
            app = getattr(self, "app", None)
            controller = getattr(app, "controller", None)
            model = controller.build_hosts_screen_model() if controller is not None else HostsScreenModel(
                title="Hosts",
                current_host="unknown",
                rows=[],
                known_hosts=[],
                diagnostics_count=0,
            )
            body = "\n".join(
                f"{'*' if row['host'] == model.current_host else ' '} {row['host']} ({row['user']}@{row['ip']}) enabled={row['enabled']}"
                for row in model.rows
            ) or "No hosts discovered."
            yield Static(body, id="hosts-content")


    class ConfigFragmentsPage(BaseSidebarRoutedScreen):
        ROUTE = "config-fragments"
        TITLE = "Config Fragments"
        ICON = "🧩"
        GROUP = "Config"
        GROUP_ORDER = 2
        ORDER = 0

        def compose_body(self) -> ComposeResult:
            state = getattr(getattr(self, "app", None), "runtime_state", {})
            config_state = state.get("config_state")
            host_fragments = getattr(config_state, "host_fragments", [])
            fragment_lines = "\n".join(f"• {name}" for name in host_fragments) or "No host fragments discovered."
            body = f"Current host: {state.get('host', 'unknown')}\nCommon: {getattr(config_state, 'common_fragment', 'n/a')}\n\nHost fragments\n{fragment_lines}"
            yield Static(body, id="config-fragments-content")


    class ToolsPage(BaseSidebarRoutedScreen):
        ROUTE = "tools"
        TITLE = "Tools"
        ICON = "🛠️"
        GROUP = "Maintenance"
        GROUP_ORDER = 4
        ORDER = 0

        def compose_body(self) -> ComposeResult:
            app = getattr(self, "app", None)
            controller = getattr(app, "controller", None)
            state = getattr(app, "runtime_state", {}) if app is not None else {}
            model = controller.build_tools_screen_model() if controller is not None else ToolsScreenModel(
                title="Tools",
                current_host=str(state.get("host", "unknown")),
                context=str(state.get("context", "default")),
                rows=[],
                diagnostics=[],
            )
            rows = model.rows[:12]
            diagnostic_rows = model.diagnostics[:8]
            problem_count = sum(1 for item in diagnostic_rows if item.get("problems"))
            summary_cards = [
                StatusCardData(id="tools", title="Tools", value=str(len(model.rows)), status="info"),
                StatusCardData(id="issues", title="Issues", value=str(problem_count), status="warning"),
                StatusCardData(id="host", title="Host", value=model.current_host, status="info"),
                StatusCardData(id="context", title="Context", value=model.context, status="info"),
            ]
            tool_lines = [
                f"Host: {model.current_host}",
                f"Context: {model.context}",
                "",
                "Tools",
            ] + (
                [f"• {row.get('name', '?')} enabled={row.get('enabled', '')} phase={row.get('phase', '')}" for row in rows]
                or ["• No tools discovered."]
            ) + [
                "",
                "Diagnostics",
            ] + (
                [f"• {item.get('name', '?')}: {', '.join(item.get('problems', [])) or 'ok'}" for item in diagnostic_rows]
                or ["• No tool diagnostics."]
            )
            yield Vertical(
                PaneHeader(title="Tools", status=f"{model.current_host} · {model.context}"),
                SearchBar(placeholder="Search tools..."),
                StatusCards(cards=summary_cards, layout="grid"),
                Static("\n".join(tool_lines), id="tools-content"),
                id="tools-page",
            )


    class SymlinksPage(BaseSidebarRoutedScreen):
        ROUTE = "symlinks"
        TITLE = "Symlinks"
        ICON = "🔗"
        GROUP = "Actions"
        GROUP_ORDER = 3
        ORDER = 0

        def compose_body(self) -> ComposeResult:
            app = getattr(self, "app", None)
            controller = getattr(app, "controller", None)
            state = getattr(app, "runtime_state", {}) if app is not None else {}
            model = controller.build_symlinks_screen_model() if controller is not None else SymlinksScreenModel(
                title="Symlinks",
                current_host="unknown",
                summary="No symlink plan loaded.",
                selected_hosts=[],
                total_links=0,
                has_plan=False,
                diagnostics_count=0,
            )
            symlink_state = state.get("symlink_state")
            preview = getattr(symlink_state, "preview", [])
            preview_lines = "\n".join(
                f"• {row['host']}: {row['target']} <= {row['source']}" for row in preview
            ) or "No symlink preview available."
            body = f"{model.summary}\n\nPreview\n{preview_lines}"
            yield Static(body, id="symlinks-content")


    class BinariesPage(BaseSidebarRoutedScreen):
        ROUTE = "binaries"
        TITLE = "Binaries"
        ICON = "📦"
        GROUP = "Actions"
        GROUP_ORDER = 3
        ORDER = 10

        def compose_body(self) -> ComposeResult:
            state = getattr(getattr(self, "app", None), "runtime_state", {})
            binaries_state = state.get("binaries_state")
            rows = getattr(binaries_state, "rows", [])
            summary = f"total={getattr(binaries_state, 'total', 0)} enabled={getattr(binaries_state, 'enabled', 0)}"
            body = "\n".join(
                [summary, "", "Rows"] + [f"• {row.get('name', '?')} enabled={row.get('enabled', '')}" for row in rows[:10]]
            )
            yield Static(body, id="binaries-content")


    class CompletionsPage(BaseSidebarRoutedScreen):
        ROUTE = "completions"
        TITLE = "Completions"
        ICON = "⌨️"
        GROUP = "Actions"
        GROUP_ORDER = 3
        ORDER = 20

        def compose_body(self) -> ComposeResult:
            state = getattr(getattr(self, "app", None), "runtime_state", {})
            completions_state = state.get("completions_state")
            rows = getattr(completions_state, "rows", [])
            summary = f"total={getattr(completions_state, 'total', 0)} enabled={getattr(completions_state, 'enabled', 0)}"
            body = "\n".join(
                [summary, "", "Rows"] + [f"• {row.get('name', '?')} enabled={row.get('enabled', '')}" for row in rows[:10]]
            )
            yield Static(body, id="completions-content")


    class ShellAssetsPage(BaseSidebarRoutedScreen):
        ROUTE = "shell-assets"
        TITLE = "Shell Assets"
        ICON = "🧰"
        GROUP = "Actions"
        GROUP_ORDER = 3
        ORDER = 25

        def compose_body(self) -> ComposeResult:
            state = getattr(getattr(self, "app", None), "runtime_state", {})
            shell_assets_state = state.get("shell_assets_state")
            aliases = getattr(shell_assets_state, "aliases", [])
            env_rows = getattr(shell_assets_state, "env", [])
            functions = getattr(shell_assets_state, "functions", [])
            diagnostics = getattr(shell_assets_state, "diagnostics", [])
            lines = [
                f"Host: {getattr(shell_assets_state, 'current_host', state.get('host', 'unknown'))}",
                f"Context: {getattr(shell_assets_state, 'context', state.get('context', 'default'))}",
                f"aliases={len(aliases)} env={len(env_rows)} functions={len(functions)}",
                "",
                "Aliases",
            ] + ([f"• {row.get('name', '?')} enabled={row.get('enabled', '')}" for row in aliases[:5]] or ["• None"]) + [
                "",
                "Diagnostics",
            ] + ([f"• {message}" for message in diagnostics[:5]] or ["• No shell-asset diagnostics."])
            yield Static("\n".join(lines), id="shell-assets-content")


    class ZshPage(BaseSidebarRoutedScreen):
        ROUTE = "zsh"
        TITLE = "Zsh"
        ICON = "🐚"
        GROUP = "Actions"
        GROUP_ORDER = 3
        ORDER = 27

        def compose_body(self) -> ComposeResult:
            state = getattr(getattr(self, "app", None), "runtime_state", {})
            zsh_state = state.get("zsh_state")
            sources = getattr(zsh_state, "sources", [])
            files = getattr(zsh_state, "files", [])
            diagnostics = getattr(zsh_state, "diagnostics", [])
            lines = [
                f"Host: {getattr(zsh_state, 'current_host', state.get('host', 'unknown'))}",
                f"Context: {getattr(zsh_state, 'context', state.get('context', 'default'))}",
                f"sources={len(sources)} files={len(files)}",
                "",
                "Sources",
            ] + ([f"• {row.get('logical_name', row.get('name', '?'))} phase={row.get('phase', '')}" for row in sources[:5]] or ["• None"]) + [
                "",
                "Diagnostics",
            ] + ([f"• {message}" for message in diagnostics[:5]] or ["• No zsh diagnostics."])
            yield Static("\n".join(lines), id="zsh-content")


    class OperationsPage(BaseSidebarRoutedScreen):
        ROUTE = "operations"
        TITLE = "Operations"
        ICON = "⚙️"
        GROUP = "Actions"
        GROUP_ORDER = 3
        ORDER = 30

        def compose_body(self) -> ComposeResult:
            state = getattr(getattr(self, "app", None), "runtime_state", {})
            operations_state = state.get("operations_state")
            recent = getattr(operations_state, "recent_actions", [])
            lines = [
                f"Host: {getattr(operations_state, 'current_host', state.get('host', 'unknown'))}",
                f"rsync available={getattr(operations_state, 'rsync_available', True)}",
                f"git available={getattr(operations_state, 'git_available', True)}",
                "",
                "Recent actions",
            ] + ([f"• {item}" for item in recent] or ["• No operations executed yet."])
            yield Static("\n".join(lines), id="operations-content")


    class DiagnosticsPage(BaseSidebarRoutedScreen):
        ROUTE = "diagnostics"
        TITLE = "Diagnostics"
        ICON = "🩺"
        GROUP = "Support"
        GROUP_ORDER = 4
        ORDER = 0

        def compose_body(self) -> ComposeResult:
            app = getattr(self, "app", None)
            controller = getattr(app, "controller", None)
            state = getattr(app, "runtime_state", {}) if app is not None else {}
            model = controller.build_diagnostics_screen_model() if controller is not None else DiagnosticsScreenModel(
                title="Diagnostics",
                messages=list(state.get("diagnostics", ["No diagnostics available."])),
                count=len(state.get("diagnostics", ["No diagnostics available."])),
            )
            pending = state.get("pending_confirmation")
            lines: list[str] = []
            if pending:
                lines.extend(
                    [
                        "Pending confirmation",
                        f"• {pending.get('message', pending.get('action', 'pending action'))}",
                        "",
                    ]
                )
            lines.extend(f"• {message}" for message in model.messages)
            yield Static("\n".join(lines), id="diagnostics-content")


    class DotCliTuiApp(BaseShellTuiApp):
        TITLE = "dotcli"
        SUB_TITLE = ""
        COMMAND_CONFIG_PATH = Path(__file__).with_name("commands.json")
        BINDINGS = BaseShellTuiApp.BINDINGS + [
            ("ctrl+p", "command_palette", "Commands"),
            ("/", "command_palette", "Commands"),
            ("f", "filter", "Filter"),
            ("f6", "toggle_sidebar", "Toggle Sidebar"),
        ]
        CSS = """
        #body {
            height: 1fr;
            width: 1fr;
        }
        #content-switcher {
            height: 1fr;
            width: 1fr;
        }
        #content-switcher > * {
            height: 1fr;
            width: 1fr;
        }
        #dashboard-content, #hosts-content, #config-fragments-content,
        #symlinks-content, #binaries-content, #completions-content,
        #shell-assets-content, #zsh-content, #operations-content, #diagnostics-content {
            padding: 1 2;
        }
        """

        def __init__(self, *, host: str | None = None, context: str | None = None, **kwargs: Any) -> None:
            super().__init__(
                command_config_path=self.COMMAND_CONFIG_PATH if self.COMMAND_CONFIG_PATH.exists() else None,
                **kwargs,
            )
            self.controller = DotCliTuiController(host=host, context=context)
            self.runtime_state = self.controller.runtime_state

        def header_icons(self) -> list[HeaderIcon]:
            return [
                HeaderIcon(id="sidebar", icon="☰", tooltip="Toggle sidebar", action="toggle_sidebar", variant="primary"),
                *super().header_icons(),
            ]

        def register_pages(self):
            return build_page_specs()

        def register_modal_routes(self) -> None:
            self.nav.register("confirm", self._build_confirm_modal, cache=False)
            self.nav.register("error", self._build_error_modal, cache=False)

        def _build_confirm_modal(self) -> Any:
            return ConfirmModal(
                title="Confirm Action",
                message="Confirm the requested dotcli action.",
                on_confirm=lambda confirmed: self.confirm_pending_action() if confirmed else self.cancel_pending_action(),
            )

        def _build_error_modal(self) -> Any:
            return ErrorModal(
                title="dotcli TUI Error",
                message="The requested action could not be completed.",
            )

        def action_command_palette(self) -> None:
            commands = getattr(self, "commands", []) or []
            self.push_screen(CommandPalette(commands=commands, on_select=self.on_command_selected))

        def action_filter(self) -> None:
            self.push_screen(FilterSheet(title="Filter dotcli pages"))

        def on_command_selected(self, command_id: str) -> None:
            for command in getattr(self, "commands", []):
                current_id = getattr(command, "id", None) or getattr(command, "name", None)
                if str(current_id) != command_id:
                    continue
                meta = getattr(command, "meta", {}) or {}
                route = meta.get("route")
                action = meta.get("action")
                if route:
                    self.nav.goto(str(route))
                    return
                if action and hasattr(self, str(action)):
                    method = getattr(self, str(action))
                    args = meta.get("args", []) or []
                    kwargs = meta.get("kwargs", {}) or {}
                    if not isinstance(args, (list, tuple)):
                        args = [args]
                    if not isinstance(kwargs, dict):
                        kwargs = {}
                    method(*args, **kwargs)
                    return



        def refresh_hosts_page(self) -> Any:
            return self.controller.refresh_hosts_page()

        def refresh_config_page(self) -> Any:
            return self.controller.refresh_config_page()

        def refresh_binaries_page(self) -> Any:
            return self.controller.refresh_binaries_page()

        def refresh_completions_page(self) -> Any:
            return self.controller.refresh_completions_page()

        def refresh_shell_assets_page(self) -> Any:
            return self.controller.refresh_shell_assets_page()

        def refresh_zsh_page(self) -> Any:
            return self.controller.refresh_zsh_page()

        def refresh_diagnostics_page(self) -> Any:
            return self.controller.refresh_diagnostics_page()

        def refresh_operations_page(self) -> Any:
            return self.controller.refresh_operations_page()

        def refresh_tools_page(self) -> Any:
            return self.controller.refresh_tools_page()

        def set_tool_enabled(self, name: str, enabled: bool | None = None, toggle: bool = False) -> Any:
            return self.controller.set_tool_enabled(name, enabled=enabled, toggle=toggle)

        def sync_tool_init(self) -> Any:
            return self.controller.sync_tool_init()

        def run_tool_lifecycle(self, name: str, action: str) -> Any:
            return self.controller.run_tool_lifecycle(name, action)

        def select_host(self, host: str) -> str:
            return self.controller.select_host(host)

        def plan_symlinks_for_current_host(self, *, all_hosts: bool = False, selected_host: str | None = None) -> Any:
            return self.controller.plan_symlinks_for_current_host(all_hosts=all_hosts, selected_host=selected_host)

        def apply_current_symlink_plan(self, *, dry_run: bool = False, force: bool = False) -> Any:
            return self.controller.apply_current_symlink_plan(dry_run=dry_run, force=force)

        def set_shell_asset_enabled(self, kind: str, key_or_name: str, enabled: bool) -> Any:
            return self.controller.set_shell_asset_enabled(kind, key_or_name, enabled)

        def set_zsh_mode(self, mode: str) -> Any:
            return self.controller.set_zsh_mode(mode)

        def set_plugin_enabled(self, plugin_name: str, enabled: bool) -> Any:
            return self.controller.set_plugin_enabled(plugin_name, enabled)

        def normalize_zsh_sources(self, *, write_filename_prefixes: bool = False) -> Any:
            return self.controller.normalize_zsh_sources(write_filename_prefixes=write_filename_prefixes)

        def run_rsync_sync(self, *, dry_run: bool = False, verbose: bool = False) -> Any:
            return self.controller.run_rsync_sync(dry_run=dry_run, verbose=verbose)

        def run_rsync_exec(self, command: list[str] | tuple[str, ...] | str, *, dry_run: bool = False, verbose: bool = False) -> Any:
            return self.controller.run_rsync_exec(command, dry_run=dry_run, verbose=verbose)

        def run_git_action(self, action: str, *, dry_run: bool = False, verbose: bool = False, auto_add: bool = False) -> Any:
            return self.controller.run_git_action(action, dry_run=dry_run, verbose=verbose, auto_add=auto_add)

        def load_tools_state(self, host: str | None = None, context: str | None = None) -> Any:
            return load_tools_state(host, context)

        def request_apply_symlink_plan(self, *, dry_run: bool = False, force: bool = False) -> Any:
            return self.controller.request_apply_symlink_plan(dry_run=dry_run, force=force)

        def request_rsync_sync(self, *, dry_run: bool = False, verbose: bool = False) -> Any:
            return self.controller.request_rsync_sync(dry_run=dry_run, verbose=verbose)

        def request_rsync_exec(self, command: list[str] | tuple[str, ...] | str, *, dry_run: bool = False, verbose: bool = False) -> Any:
            return self.controller.request_rsync_exec(command, dry_run=dry_run, verbose=verbose)

        def request_git_action(self, action: str, *, dry_run: bool = False, verbose: bool = False, auto_add: bool = False) -> Any:
            return self.controller.request_git_action(action, dry_run=dry_run, verbose=verbose, auto_add=auto_add)

        def confirm_pending_action(self) -> Any:
            return self.controller.confirm_pending_action()

        def cancel_pending_action(self) -> Any:
            return self.controller.cancel_pending_action()

        def dismiss_diagnostic(self, index: int = -1) -> str | None:
            return self.controller.dismiss_diagnostic(index)

        def clear_diagnostics(self) -> list[str]:
            return self.controller.clear_diagnostics()
