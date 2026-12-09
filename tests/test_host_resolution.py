from types import SimpleNamespace

from dotcli import host_resolution


def test_hostname_command_normalizes_hyphens_to_underscore(monkeypatch):
    monkeypatch.delenv("DOTCLI_HOST", raising=False)
    monkeypatch.delenv("TERMUX_VERSION", raising=False)
    monkeypatch.setenv("HOSTNAME", "ignored.example.com")

    monkeypatch.setattr(
        host_resolution,
        "load_hosts_manifest",
        lambda: (None, {"mike_work": {"enabled": True}}),
    )

    def fake_run(*args, **kwargs):
        return SimpleNamespace(stdout="mike-work\n")

    monkeypatch.setattr(host_resolution, "run_cancellable", fake_run)

    details = host_resolution.host_detection_details()

    assert details["hostname_cmd_raw"] == "mike-work"
    assert details["hostname_cmd_normalized"] == "mike_work"
    assert details["resolved_host"] == "mike_work"
    assert details["reason"] == "hostname command"


def test_hostname_command_wins_over_termux_version_for_termux_root(monkeypatch):
    monkeypatch.delenv("DOTCLI_HOST", raising=False)
    monkeypatch.setenv("TERMUX_VERSION", "13.0")
    monkeypatch.setenv("HOSTNAME", "ignored.example.com")

    monkeypatch.setattr(
        host_resolution,
        "load_hosts_manifest",
        lambda: (
            None,
            {
                "termux_root": {"enabled": True, "kind": "termux"},
                "termux": {"enabled": True},
            },
        ),
    )

    def fake_run(*args, **kwargs):
        return SimpleNamespace(stdout="termux-root\n")

    monkeypatch.setattr(host_resolution, "run_cancellable", fake_run)

    details = host_resolution.host_detection_details()

    assert details["hostname_cmd_raw"] == "termux-root"
    assert details["hostname_cmd_normalized"] == "termux_root"
    assert details["resolved_host"] == "termux_root"
    assert details["reason"] == "hostname command"
