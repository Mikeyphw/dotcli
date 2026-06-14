
from dotcli.web.state import (
    apply_symlinks_state,
    load_dashboard_state,
    load_diagnostics_state,
    load_hosts_state,
    load_symlinks_state,
)


def test_load_hosts_state_returns_current_host_and_rows(monkeypatch):
    monkeypatch.setattr("dotcli.web.state.get_host", lambda: "termux")
    monkeypatch.setattr(
        "dotcli.web.state.load_hosts_manifest",
        lambda path, legacy_paths: (
            path,
            {
                "termux": {"user": "u", "ip": "1.1.1.1", "enabled": True},
                "work": {"user": "w", "ip": "2.2.2.2", "enabled": False},
            },
        ),
    )

    state = load_hosts_state()

    assert state.current_host == "termux"
    assert state.known_hosts == ["termux", "work"]
    assert state.rows[1]["enabled"] == "no"


def test_load_diagnostics_state_reports_fallback_message(monkeypatch):
    monkeypatch.setattr("dotcli.web.state.get_host", lambda: "termux")
    monkeypatch.setattr("dotcli.web.state.zsh_service.zsh_doctor", lambda host, context: [])
    monkeypatch.setattr("dotcli.web.state.binaries_service.binary_doctor", lambda: [])
    monkeypatch.setattr("dotcli.web.state.completions_service.completion_doctor", lambda: [])

    state = load_diagnostics_state()

    assert state.current_host == "termux"
    assert state.context == "default"
    assert state.messages == ["No diagnostics reported by shared services."]


def test_load_dashboard_state_builds_summary_cards(monkeypatch):
    monkeypatch.setattr(
        "dotcli.web.state.load_hosts_state",
        lambda host=None: type("HostsState", (), {"current_host": "termux", "rows": [], "known_hosts": ["termux", "work"]})(),
    )
    monkeypatch.setattr(
        "dotcli.web.state.load_diagnostics_state",
        lambda host=None, context=None: type("DiagState", (), {"current_host": "termux", "context": "default", "messages": ["x", "y"]})(),
    )

    state = load_dashboard_state()

    assert [card.title for card in state.cards] == ["Current host", "Known hosts", "Diagnostics"]
    assert state.cards[1].value == "2"
    assert state.cards[2].value == "2"


def test_load_symlinks_state_flattens_plan(monkeypatch):
    monkeypatch.setattr("dotcli.web.state.get_host", lambda: "termux")
    monkeypatch.setattr("dotcli.web.state._available_hosts", lambda: ["termux", "work"])
    monkeypatch.setattr(
        "dotcli.web.state._load_symlink_plan_state",
        lambda host=None, all_hosts=False: (
            "termux",
            ["termux"],
            [type("Row", (), {"host": "termux", "scope": "common", "source": "a", "target": "/tmp/.gitconfig", "file_type": "file", "executable": False, "executable_hint": False})()],
        ),
    )

    state = load_symlinks_state()

    assert state.current_host == "termux"
    assert state.selected_hosts == ["termux"]
    assert state.total_links == 1
    assert state.rows[0].target.endswith(".gitconfig")


def test_apply_symlinks_state_returns_apply_summary(monkeypatch):
    row = type("Row", (), {"host": "termux", "scope": "common", "source": "a", "target": "/tmp/.gitconfig", "file_type": "file", "executable": False, "executable_hint": False})()
    monkeypatch.setattr(
        "dotcli.web.state.load_symlinks_state",
        lambda host=None, all_hosts=False: type(
            "State",
            (),
            {
                "current_host": "termux",
                "available_hosts": ["termux"],
                "selected_hosts": ["termux"],
                "rows": [row],
                "total_links": 1,
                "summary": "1 links planned across 1 host(s)",
                "error": None,
            },
        )(),
    )
    monkeypatch.setattr("dotcli.web.state.load_symlink_config", lambda: {})
    monkeypatch.setattr(
        "dotcli.web.state.apply_symlink_plan",
        lambda config, hosts, force=False: {"created": ["x"], "skipped": [], "errors": [], "backups": []},
    )

    state = apply_symlinks_state()

    assert state.apply_summary is not None
    assert state.apply_summary.created == 1
    assert state.apply_summary.errors == 0
