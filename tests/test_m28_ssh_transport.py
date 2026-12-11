"""Exercise SSH dispatch, failure boundaries and supervised wake requests."""

from __future__ import annotations

import json
import os
import socketserver
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from dotcli import rsync
from dotcli.cancellation import (
    CancellationToken,
    OperationCancelled,
    cancellation_scope,
)
from dotcli.errors import ValidationError
from dotcli.ssh_wake import request_wake
from dotcli.web.state import _capture_service_call


@pytest.fixture
def fake_ssh(tmp_path, monkeypatch):
    """Real child process, deterministic SSH protocol *substitute*, no remote host."""
    executable = tmp_path / "ssh"
    ledger = tmp_path / "dispatch.jsonl"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import os, sys, json\n"
        "with open(os.environ['SSH_FIXTURE_LOG'], 'a') as f:\n"
        "    f.write(json.dumps(sys.argv[1:])+'\\n')\n"
        "if sys.argv[-1] == 'date':\n"
        "    if os.environ.get('SSH_PROBE_FAIL'):\n"
        "        print(os.environ['SSH_PROBE_FAIL'], file=sys.stderr); sys.exit(255)\n"
        "    print('fixture ready'); sys.exit(0)\n"
        "print('private remote stdout')\n"
        "if os.environ.get('SSH_COMMAND_FAIL'):\n"
        "    print(os.environ['SSH_COMMAND_FAIL'], file=sys.stderr); sys.exit(255)\n"
        "if os.environ.get('SSH_COMMAND_RC'):\n"
        "    sys.exit(int(os.environ['SSH_COMMAND_RC']))\n"
        "print('private remote stderr', file=sys.stderr)\n"
    )
    executable.chmod(0o755)
    monkeypatch.setenv("SSH_FIXTURE_LOG", str(ledger))
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ.get('PATH', '')}")
    metadata = {
        "kind": "termux",
        "ssh_host": "alice@phone",
        "port": 8022,
        "wake_method": "http_post",
        "ip": "192.0.2.10",
        "wake_port": 8080,
    }
    monkeypatch.setattr(rsync, "_load_hosts_config", lambda: {"phone": metadata})
    return metadata, lambda: (
        [json.loads(line) for line in ledger.read_text().splitlines()]
        if ledger.exists()
        else []
    )


@pytest.mark.parametrize(
    "destination",
    [
        "-oProxyCommand=bad",
        "alice@-host",
        "a b",
        "alice@host;id",
        "alice@host\n",
        "alice@host@other",
        "::invalid",
        "[host]:22",
        "[host]",
        "fe80::1%evil zone",
    ],
)
def test_invalid_destination_refused(destination):
    with pytest.raises(ValidationError):
        rsync._ssh_command_for({"ssh_host": destination}, "id")


@pytest.mark.parametrize("port", [False, True, 0, -1, 65536, "22"])
def test_invalid_port_refused(port):
    with pytest.raises(ValidationError):
        rsync._ssh_command_for({"ssh_host": "phone", "port": port}, "id")


def test_ipv6_and_shared_policy(monkeypatch):
    metadata = {"ssh_host": "alice@[2001:0db8::1]", "port": 2222}
    probe = rsync._ssh_test_cmd(metadata)
    command = rsync._ssh_command_for(metadata, "printf '%s' 'x y'")
    assert probe[:-1] == command[:-1]
    assert command[-4:] == ["-p", "2222", "alice@2001:db8::1", "printf '%s' 'x y'"]
    for option in (
        "StrictHostKeyChecking=yes",
        "UpdateHostKeys=no",
        "ControlPath=none",
        "ControlMaster=no",
        "ClearAllForwardings=yes",
        "ForwardAgent=no",
        "ForwardX11=no",
        "PermitLocalCommand=no",
        "RequestTTY=no",
        "BatchMode=yes",
        "ConnectionAttempts=1",
        "ConnectTimeout=8",
        "ServerAliveInterval=5",
        "ServerAliveCountMax=2",
    ):
        assert option in command
    monkeypatch.setattr(rsync, "_load_hosts_config", lambda: {"phone": metadata})
    seen = []

    def run(cmd, **kwargs):
        seen.append(cmd)
        return rsync.TransportResult(True, "phone", tuple(cmd))

    monkeypatch.setattr(rsync, "_run_transport_command", run)
    assert rsync.rsync_sync_result("phone", dry_run=True).ok
    assert seen[0][-1] == "alice@[2001:db8::1]:.dotfiles"
    assert "StrictHostKeyChecking=yes" in seen[0][seen[0].index("-e") + 1]


def test_remote_arguments_are_one_exact_shell_command(fake_ssh):
    _, calls = fake_ssh
    command = "printf '%s\\n' 'a b; $HOME'"
    result = rsync.rsync_exec_result("phone", command)
    assert result.ok and result.attempts == 1 and not result.woke
    assert [call[-1] for call in calls()] == ["date", command]
    assert calls()[0][:-1] == calls()[1][:-1]
    assert result.stdout == "private remote stdout\n"
    assert result.stderr == "private remote stderr\n"


@pytest.mark.parametrize(
    "error,classification",
    [
        ("Permission denied (publickey)", "authentication"),
        ("REMOTE HOST IDENTIFICATION HAS CHANGED!", "identity"),
        ("Host key verification failed.", "identity"),
        ("opaque failure", "unknown"),
    ],
)
def test_failed_probe_never_wakes_or_dispatches(
    fake_ssh, monkeypatch, error, classification
):
    _, calls = fake_ssh
    monkeypatch.setenv("SSH_PROBE_FAIL", error)
    monkeypatch.setattr(
        rsync,
        "termux_trigger",
        lambda *a, **kw: pytest.fail("non-connectivity failure must not wake"),
    )
    result = rsync.rsync_exec_result("phone", "mutation")
    assert not result.ok and result.classification == classification
    assert result.attempts == 0 and not result.remote_effects_uncertain
    assert [call[-1] for call in calls()] == ["date"]


def test_wake_before_dispatch_uses_original_metadata_snapshot(fake_ssh, monkeypatch):
    meta, calls = fake_ssh
    monkeypatch.setenv(
        "SSH_PROBE_FAIL", "ssh: connect to host phone port 8022: Connection refused"
    )
    wakes = []

    def wake(host, verbose=False, *, metadata):
        wakes.append((host, metadata.copy()))
        # The current file/config can change, but this operation must keep its selected endpoint.
        meta["ssh_host"] = "other"
        monkeypatch.delenv("SSH_PROBE_FAIL")
        return True

    monkeypatch.setattr(rsync, "termux_trigger", wake)
    result = rsync.rsync_exec_result("phone", "mutation")
    assert result.ok and result.woke and result.attempts == 1
    assert wakes[0][1]["ssh_host"] == "alice@phone"
    assert [call[-2:] for call in calls()] == [
        ["alice@phone", "date"],
        ["alice@phone", "mutation"],
    ]
    assert len(wakes) == 1


@pytest.mark.parametrize(
    "error",
    [
        "Connection reset by peer",
        "Connection refused",
        "Host key verification failed.",
        "opaque failure",
    ],
)
def test_mutating_255_is_never_replayed(fake_ssh, monkeypatch, error):
    _, calls = fake_ssh
    monkeypatch.setenv("SSH_COMMAND_FAIL", error)
    monkeypatch.setattr(
        rsync,
        "termux_trigger",
        lambda *a, **kw: pytest.fail("dispatched mutation must never wake or retry"),
    )
    result = rsync.rsync_exec_result("phone", "mutation")
    assert not result.ok and result.attempts == 1 and result.remote_effects_uncertain
    assert result.returncode == 255 and "no automatic replay" in result.error
    assert [call[-1] for call in calls()] == ["date", "mutation"]


def test_remote_nonzero_is_preserved(fake_ssh, monkeypatch):
    _, calls = fake_ssh
    monkeypatch.setenv("SSH_COMMAND_RC", "7")
    result = rsync.rsync_exec_result("phone", "mutation")
    assert (
        not result.ok and result.returncode == 7 and result.classification == "command"
    )
    assert [call[-1] for call in calls()] == ["date", "mutation"]


def test_dry_run_and_disabled_host_never_dispatch(fake_ssh):
    meta, calls = fake_ssh
    result = rsync.rsync_exec_result("phone", "mutation", dry_run=True)
    assert result.ok and result.attempts == 0 and calls() == []
    meta["enabled"] = False
    assert not rsync.rsync_exec_result("phone", "mutation").ok
    assert not rsync.is_host_online("phone")
    assert calls() == []


def test_legacy_read_does_not_migrate(tmp_path, monkeypatch):
    target = tmp_path / "hosts.yaml"
    legacy = tmp_path / "hosts.json"
    legacy.write_text('{"phone": {"ssh_host": "phone"}}')
    monkeypatch.setattr(rsync, "hosts_file", lambda: target)
    monkeypatch.setattr(rsync, "legacy_hosts_files", lambda: [legacy])
    assert rsync.get_host_metadata("phone") == {"ssh_host": "phone"}
    assert not target.exists()


def test_readiness_wait_has_one_absolute_deadline(monkeypatch):
    now = [0.0]
    timeouts = []
    monkeypatch.setattr(rsync.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(
        rsync,
        "wait_or_cancel",
        lambda seconds, **kw: now.__setitem__(0, now[0] + seconds),
    )

    def probe(cmd, *, host, timeout, mutating):
        assert not mutating
        timeouts.append(timeout)
        now[0] += timeout
        return rsync.TransportResult(False, host, tuple(cmd), classification="timeout")

    monkeypatch.setattr(rsync, "_run_transport_command", probe)
    assert not rsync._wait_for_ssh("phone", {"ssh_host": "phone"}, False, "wake")
    assert timeouts == [12, 12, 3] and now[0] == 30


def test_readiness_wait_stops_on_identity_failure(monkeypatch):
    calls = []
    monkeypatch.setattr(rsync, "wait_or_cancel", lambda *a, **kw: None)

    def probe(cmd, **kwargs):
        calls.append(cmd)
        return rsync.TransportResult(
            False, "phone", tuple(cmd), classification="identity"
        )

    monkeypatch.setattr(rsync, "_run_transport_command", probe)
    assert not rsync._wait_for_ssh("phone", {"ssh_host": "phone"}, False, "wake")
    assert len(calls) == 1


def test_supervised_timeout_reports_uncertainty():
    result = rsync._run_transport_command(
        [sys.executable, "-c", "import time; time.sleep(10)"],
        host="phone",
        timeout=0.15,
    )
    assert (
        not result.ok
        and result.classification == "timeout"
        and result.remote_effects_uncertain
    )
    assert "no automatic replay" in result.diagnostics


def test_cancelled_child_is_not_retried(tmp_path):
    ready = tmp_path / "ready"
    token = CancellationToken()

    def cancel():
        deadline = time.monotonic() + 4
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        token.request()

    thread = threading.Thread(target=cancel)
    thread.start()
    try:
        with cancellation_scope(token), pytest.raises(OperationCancelled) as exc:
            rsync._run_transport_command(
                [
                    sys.executable,
                    "-c",
                    "import sys,time; from pathlib import Path; Path(sys.argv[1]).touch(); time.sleep(10)",
                    str(ready),
                ],
                host="phone",
                timeout=5,
            )
        assert ready.exists() and exc.value.recovery_required
    finally:
        thread.join(timeout=5)


@pytest.fixture
def wake_server():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            calls.append(
                (
                    self.path,
                    self.rfile.read(int(self.headers.get("Content-Length", "0"))),
                )
            )
            if self.server.redirect:
                self.send_response(307)
                self.send_header("Location", "/unexpected")
                self.end_headers()
            else:
                self.send_response(204)
                self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.redirect = False
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, calls, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_http_wake_real_child_and_no_redirect_or_proxy(wake_server, monkeypatch):
    server, calls, url = wake_server
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.setenv("no_proxy", "")
    result = rsync._run_transport_command(
        [sys.executable, "-m", "dotcli.ssh_wake", url], host="phone", timeout=3
    )
    assert result.ok and calls == [("/", b"wake-ssh")]
    server.redirect = True
    result = rsync._run_transport_command(
        [sys.executable, "-m", "dotcli.ssh_wake", url], host="phone", timeout=3
    )
    assert not result.ok and calls == [("/", b"wake-ssh"), ("/", b"wake-ssh")]
    assert not request_wake(url + "/unexpected")


def test_web_uncertainty_message_preserves_confidentiality():
    result = rsync.TransportResult(
        False,
        "private-host",
        ("ssh", "private-command"),
        stdout="secret",
        stderr="secret error",
        remote_effects_uncertain=True,
    )
    ok, output = _capture_service_call(lambda: result, confidential_output=True)
    assert not ok and "uncertain" in output and "no automatic replay" in output
    assert "private" not in output and "secret" not in output


def test_missing_client_is_a_failure_not_a_probe_retry(monkeypatch):
    monkeypatch.setenv("PATH", "")
    result = rsync._run_transport_command(
        ["ssh", "phone", "date"], host="phone", mutating=False
    )
    assert (
        not result.ok
        and result.classification == "os-error"
        and not result.remote_effects_uncertain
    )


def test_legacy_wake_requires_explicit_address(monkeypatch, tmp_path):
    helper = tmp_path / "send_command"
    helper.touch()
    monkeypatch.setattr(rsync, "_send_command_paths", lambda: [helper])
    monkeypatch.setattr(
        rsync,
        "run_cancellable",
        lambda *a, **kw: pytest.fail(
            "missing configured IP must not use helper default"
        ),
    )
    assert not rsync.termux_trigger(
        "phone", metadata={"kind": "termux", "ssh_host": "phone"}
    )


def test_rsync_transport_never_replays_partial_transfer(monkeypatch):
    metadata = {
        "kind": "termux",
        "ssh_host": "phone",
        "wake_method": "http_post",
        "ip": "192.0.2.10",
        "wake_port": 8080,
    }
    monkeypatch.setattr(rsync, "_load_hosts_config", lambda: {"phone": metadata})
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[0] == "ssh":
            return subprocess.CompletedProcess(cmd, 0, "", "")
        raise subprocess.CalledProcessError(255, cmd, stderr="Connection reset by peer")

    monkeypatch.setattr(rsync, "run_cancellable", run)
    monkeypatch.setattr(
        rsync,
        "termux_trigger",
        lambda *a, **kw: pytest.fail("must not replay partial rsync"),
    )
    result = rsync.rsync_sync_result("phone")
    assert not result.ok and result.remote_effects_uncertain and result.attempts == 1
    assert [cmd[0] for cmd in calls] == ["ssh", "rsync"]


def test_http_wake_refuses_ssh_banner(monkeypatch):
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.sendall(b"SSH-2.0-OpenSSH_fixture\r\n")

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server:
        server.timeout = 3
        thread = threading.Thread(target=server.handle_request)
        thread.start()
        try:
            monkeypatch.setattr(
                rsync,
                "_wait_for_ssh",
                lambda *a, **kw: pytest.fail("SSH banner is not HTTP wake success"),
            )
            assert not rsync.termux_trigger(
                "phone",
                metadata={
                    "kind": "termux",
                    "ip": "127.0.0.1",
                    "wake_method": "http_post",
                    "wake_port": server.server_address[1],
                    "ssh_host": "phone",
                },
            )
        finally:
            thread.join(timeout=3)
        assert not thread.is_alive()
