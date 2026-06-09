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

    monkeypatch.setattr(host_resolution.subprocess, "run", fake_run)

    details = host_resolution.host_detection_details()

    assert details["hostname_cmd_raw"] == "mike-work"
    assert details["hostname_cmd_normalized"] == "mike_work"
    assert details["resolved_host"] == "mike_work"
    assert details["reason"] == "hostname command"
