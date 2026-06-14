
from dotcli.web.state import (
    ActionResultEntry,
    ActionResultState,
    DashboardCard,
    DashboardPageState,
    DiagnosticsPageState,
    HostsPageState,
    PaginationState,
    ShellAssetFamilyState,
    ShellAssetsPageState,
)


def test_dashboard_exposes_shared_runtime_and_diagnostics_state() -> None:
    state = DashboardPageState(
        current_host="workstation",
        context="default",
        cards=[DashboardCard(title="Current host", value="workstation", detail="default")],
        diagnostics=["one", "two"],
        known_hosts=["workstation", "laptop"],
    )

    assert state.runtime.label == "workstation:default"
    assert state.diagnostics_state.count == 2


def test_hosts_exposes_shared_query_state() -> None:
    state = HostsPageState(
        current_host="workstation",
        rows=[{"host": "workstation", "user": "me", "ip": "127.0.0.1", "enabled": "yes"}],
        known_hosts=["workstation"],
        search="work",
        sort="host",
        pagination=PaginationState(page=2, page_size=10, total_count=17, total_pages=2),
    )

    assert state.runtime.label == "workstation"
    assert state.query.search == "work"
    assert state.query.total_count == 17


def test_shell_assets_aggregate_shared_inventory_and_diagnostics_state() -> None:
    state = ShellAssetsPageState(
        current_host="workstation",
        context="default",
        families=[
            ShellAssetFamilyState(
                kind="alias",
                count=1,
                rows=[],
                diagnostics=["No issues reported."],
                inventory=["alias: host:workstation ~/.zsh/aliases.zsh"],
            ),
            ShellAssetFamilyState(
                kind="env",
                count=1,
                rows=[],
                diagnostics=["Missing export FOO"],
                inventory=[],
            ),
        ],
    )

    assert state.runtime.label == "workstation:default"
    assert state.diagnostics_state.count == 2
    assert state.inventory_state.count == 1


def test_action_result_state_reports_summary_counts() -> None:
    result = ActionResultState(
        action="rsync sync",
        scope="2 hosts",
        ok=False,
        dry_run=True,
        entries=[
            ActionResultEntry(target="alpha", ok=True, output="ok"),
            ActionResultEntry(target="beta", ok=False, output="failed"),
        ],
        selected_hosts=["alpha", "beta"],
        summary="Completed with 1 failure.",
    )

    assert result.target_count == 2
    assert result.success_count == 1
    assert result.failure_count == 1


def test_diagnostics_state_detects_actionable_messages() -> None:
    state = DiagnosticsPageState(
        current_host="workstation",
        context="default",
        messages=["No diagnostics reported by shared services."],
    )
    assert state.diagnostics_state.has_actionable_messages is False

    warning = DiagnosticsPageState(
        current_host="workstation",
        context="default",
        messages=["Broken completion link"],
    )
    assert warning.diagnostics_state.has_actionable_messages is True
