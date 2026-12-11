"""Native synchronization batch boundaries shared by CLI and Web."""

import json
import os
import shutil
from types import SimpleNamespace

import pytest

from dotcli import git, rsync
from dotcli.cancellation import (
    CancellationToken,
    OperationCancelled,
    cancellation_scope,
    mark_uncertain,
)
from dotcli.errors import ValidationError
from dotcli.execution_progress import progress_scope
from dotcli.web import state
from tests.test_ov09_web_backend_operation_model import _success_state


@pytest.fixture
def routes(monkeypatch):
    config = {
        name: {"ssh_host": name, "home": f"/home/{name}"} for name in ("a", "b", "c")
    }
    monkeypatch.setattr(rsync, "_load_hosts_config", lambda: config)
    return config


def result(host, ok=True, uncertain=False):
    return rsync.TransportResult(ok, host, (), remote_effects_uncertain=uncertain)


def run_batch(names, call, *, operation="sync", **kwargs):
    return rsync.execute_host_batch(
        rsync.prepare_host_batch(names, operation),
        call,
        succeeded=lambda value: value.ok,
        **kwargs,
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"enabled": False},
        {},
        {"ssh_host": "-bad"},
        {"ssh_host": "b", "port": 99999},
        {"ssh_host": "b", "home": "/home/../bad"},
    ],
)
def test_complete_preflight_refuses_later_invalid_target(routes, bad):
    routes["b"] = bad
    with pytest.raises(ValidationError):
        run_batch(
            ["a", "b"], lambda host: pytest.fail("dispatch before complete preflight")
        )


@pytest.mark.parametrize("operation", ["git", "exec", "sync"])
def test_duplicate_endpoint_refused_before_any_dispatch(routes, operation):
    routes["b"] = {**routes["a"], "ssh_host": "A", "port": 22}
    with pytest.raises(ValidationError, match="Overlapping configured endpoints"):
        rsync.prepare_host_batch(["a", "b"], operation)


def test_implicit_user_cannot_prove_distinct_command_endpoint(routes):
    routes["b"]["ssh_host"] = "owner@a"
    with pytest.raises(ValidationError, match="Overlapping"):
        rsync.prepare_host_batch(["a", "b"], "exec")


def test_distinct_explicit_homes_share_transport_but_nested_homes_refused(routes):
    routes["b"]["ssh_host"] = "a"
    assert len(rsync.prepare_host_batch(["a", "b"], "sync").routes) == 2
    routes["b"]["home"] = "/home/a/.dotfiles/nested"
    with pytest.raises(ValidationError, match="Overlapping"):
        rsync.prepare_host_batch(["a", "b"], "sync")
    routes["b"].pop("home")
    with pytest.raises(ValidationError, match="Overlapping"):
        rsync.prepare_host_batch(["a", "b"], "sync")


def test_logical_deduplication_and_canonical_all_host_order(routes, monkeypatch):
    assert [
        r.host for r in rsync.prepare_host_batch(["b", "a", "b"], "sync").routes
    ] == ["b", "a"]
    assert rsync.select_rsync_targets(
        ["c", "b", "a", "b"], current="c", selected=[], all_hosts=True
    ) == ["a", "b"]
    monkeypatch.setattr(git, "get_hosts", lambda: ["c", "b", "a"])
    monkeypatch.setattr(git, "get_host", lambda: "c")
    assert git.select_git_targets("git-push", all_hosts=True) == ["a", "b"]


def test_git_local_label_is_reserved(routes):
    routes["local"] = {"ssh_host": "remote-local"}
    with pytest.raises(ValidationError, match="local Git work unit"):
        rsync.prepare_host_batch(["local"], "git")


def test_known_failure_preserves_other_results_and_order(routes):
    calls = []

    def call(host):
        calls.append(host)
        return result(host, ok=host != "b")

    rows = run_batch(["a", "b", "c"], call)
    assert calls == ["a", "b", "c"]
    assert [(row.target, row.ok, row.reason) for row in rows] == [
        ("a", True, ""),
        ("b", False, ""),
        ("c", True, ""),
    ]


def test_uncertain_failure_stops_without_starting_remaining_units(routes):
    events, calls = [], []

    def call(host):
        calls.append(host)
        return result(host, ok=False, uncertain=True)

    with progress_scope(lambda event, payload: events.append((event, payload))):
        rows = run_batch(["a", "b", "c"], call)
    assert calls == ["a"]
    assert rows[0].uncertain and all(not r.ok for r in rows)
    assert all("uncertain" in r.reason for r in rows[1:])
    assert events == [
        ("planned", (("remote", 3),)),
        ("started", "remote"),
        ("failed", "remote"),
    ]


def test_native_sticky_uncertainty_stops_boolean_service(routes):
    calls = []

    def call(host):
        calls.append(host)
        mark_uncertain()
        return False

    rows = rsync.execute_host_batch(
        rsync.prepare_host_batch(["a", "b"], "exec"), call, succeeded=bool
    )
    assert calls == ["a"] and rows[0].uncertain and rows[1].reason


def test_changed_configuration_is_not_rebound_between_hosts(routes):
    calls = []

    def call(host):
        calls.append(host)
        routes["b"]["ssh_host"] = "changed"
        return result(host)

    rows = run_batch(["a", "b", "c"], call)
    assert calls == ["a"] and rows[0].ok
    assert all("configuration changed" in r.reason for r in rows[1:])


def test_route_snapshot_is_bound_only_within_dispatch(routes):
    plan = rsync.prepare_host_batch(["a"], "sync")
    with plan.bind("a"):
        routes["a"]["ssh_host"] = "changed"
        assert rsync.get_host_metadata("a")["ssh_host"] == "a"
        assert rsync.get_host_metadata("b")["ssh_host"] == "b"
    assert rsync.get_host_metadata("a")["ssh_host"] == "changed"
    with pytest.raises(ValidationError, match="changed"):
        plan.assert_current()


def test_cancel_between_hosts_retains_completed_unit(routes):
    token = CancellationToken()
    calls = []

    def call(host):
        calls.append(host)
        token.request()
        return result(host)

    with cancellation_scope(token), pytest.raises(OperationCancelled) as exc:
        run_batch(["a", "b"], call)
    assert calls == ["a"] and exc.value.completed == ("target a",)
    assert not exc.value.recovery_required


@pytest.mark.parametrize(
    "action,expected",
    [("git-push", ["local", "a", "b"]), ("git-pull", ["a", "b", "local"])],
)
def test_git_order_and_native_command_binding(routes, action, expected):
    calls = []

    def local():
        calls.append("local")
        return True

    def remote(host, command):
        calls.append(host)
        assert f"/home/{host}/.local/bin/dotcli" in command
        assert ("git pull" if action == "git-push" else "git push") in command
        return host != "a"

    rows = git.execute_git_plan(action, ["a", "b"], local=local, remote=remote)
    assert calls == expected and sum(not row.ok for row in rows) == 1


def test_git_pull_stops_local_integration_on_uncertain_remote_push(routes):
    def remote(host, command):
        mark_uncertain()
        return False

    rows = git.execute_git_plan(
        "git-pull", ["a", "b"], local=lambda: pytest.fail("local pull"), remote=remote
    )
    assert [row.target for row in rows] == ["a", "b", "local"]
    assert rows[0].uncertain and all(row.reason for row in rows[1:])


def test_git_push_refuses_invalid_remote_before_local_mutation(routes):
    routes["b"]["enabled"] = False
    with pytest.raises(ValidationError):
        git.execute_git_plan(
            "git-push",
            ["a", "b"],
            local=lambda: pytest.fail("local push"),
            remote=lambda *a: pytest.fail("remote"),
        )


def test_git_push_stops_on_metadata_drift_after_local_commit(routes):
    def local():
        routes["b"]["home"] = "/other"
        return True

    rows = git.execute_git_plan(
        "git-push", ["a", "b"], local=local, remote=lambda *a: pytest.fail("remote")
    )
    assert rows[0].ok and all("configuration changed" in r.reason for r in rows[1:])


def test_cli_and_web_report_unattempted_targets(routes, monkeypatch):
    monkeypatch.setattr(rsync, "get_host", lambda: "current")
    monkeypatch.setattr(state, "get_host", lambda: "current")
    calls = []

    def transfer(host, *args, **kwargs):
        calls.append(host)
        mark_uncertain()
        return result(host, ok=False, uncertain=True)

    monkeypatch.setattr(rsync, "rsync_sync_result", transfer)
    args = SimpleNamespace(host=None, all=True, dry_run=False, verbose=False)
    cli = rsync.rsync_sync_main(args)
    assert cli.failures == ("a", "b", "c") and any(
        "Not attempted" in warning for warning in cli.warnings
    )
    assert calls == ["a"]
    calls.clear()
    snapshot = _success_state("rsync sync", "a")
    snapshot.hosts.extend(
        _success_state("rsync sync", name).hosts[0] for name in ("b", "c")
    )
    monkeypatch.setattr(state, "load_operations_state", lambda **kwargs: snapshot)
    web = state.run_operation_action(
        "rsync-sync", hosts=["a", "b", "c"], dry_run=False
    ).result
    assert not web.ok and calls == ["a"]
    assert [entry.target for entry in web.entries] == ["a", "b", "c"]
    assert "uncertain" in web.entries[0].output and all(
        "Not attempted" in entry.output for entry in web.entries[1:]
    )


@pytest.fixture
def native_batch(tmp_path, monkeypatch, routes):
    if not shutil.which("rsync"):
        pytest.skip("native rsync unavailable")
    source = tmp_path / "source"
    source.mkdir()
    (source / "managed").write_text("content")
    home = tmp_path / "local"
    home.mkdir()
    helpers = tmp_path / "helpers"
    helpers.mkdir()
    log = tmp_path / "dispatches"
    for name in routes:
        receiver = tmp_path / f"receiver-{name}"
        receiver.mkdir()
        routes[name]["home"] = str(receiver)
    ssh = helpers / "ssh"
    ssh.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "args=sys.argv[1:]\n"
        "while args and args[0] in ('-o','-p','-l'): args=args[2:]\n"
        "host=args.pop(0); homes=json.loads(os.environ['M30_HOMES'])\n"
        "assert host in homes\n"
        "with open(os.environ['M30_LOG'],'a') as f: f.write(host+'\\n')\n"
        "os.execvpe('sh',['sh','-c',' '.join(args)],dict(os.environ, HOME=homes[host]))\n"
    )
    ssh.chmod(0o755)
    monkeypatch.setenv("PATH", str(helpers) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("M30_LOG", str(log))
    monkeypatch.setenv(
        "M30_HOMES", json.dumps({name: meta["home"] for name, meta in routes.items()})
    )
    monkeypatch.setattr(rsync, "DOTFILES_DIR", source)
    return routes, log


def test_real_rsync_batch_preview_and_live_preserve_unrelated_files(native_batch):
    from pathlib import Path

    config, log = native_batch
    for meta in config.values():
        target = Path(meta["home"]) / ".dotfiles"
        target.mkdir()
        (target / "private-unmanaged").write_text("keep")
    rows = run_batch(
        ["b", "a"], lambda host: rsync.rsync_sync_result(host, dry_run=True)
    )
    assert all(row.ok for row in rows) and log.read_text().splitlines() == ["b", "a"]
    assert all(
        not (Path(meta["home"]) / ".dotfiles/managed").exists()
        for meta in config.values()
    )
    rows = run_batch(["b", "a"], rsync.rsync_sync_result)
    assert all(row.ok for row in rows) and log.read_text().splitlines() == [
        "b",
        "a",
        "b",
        "a",
    ]
    for host in ("a", "b"):
        target = Path(config[host]["home"]) / ".dotfiles"
        assert (target / "managed").read_text() == "content"
        assert (target / "private-unmanaged").read_text() == "keep"
    assert not (Path(config["c"]["home"]) / ".dotfiles/managed").exists()


def test_real_rsync_receiver_refusal_stops_later_host(native_batch):
    from pathlib import Path

    config, log = native_batch
    Path(config["b"]["home"]).rmdir()
    rows = run_batch(["a", "b", "c"], rsync.rsync_sync_result)
    assert rows[0].ok and not rows[1].ok and rows[1].uncertain and rows[2].reason
    assert log.read_text().splitlines() == ["a", "b"]
    assert (Path(config["a"]["home"]) / ".dotfiles/managed").read_text() == "content"
    assert not (Path(config["c"]["home"]) / ".dotfiles").exists()


def test_cli_uncertain_batch_retains_exact_recovery_reservation(routes):
    from dotcli.execution_coordinator import (
        coordinated_execution,
        execution_receipt,
        execution_status,
        reconcile_execution,
    )

    with coordinated_execution("cli", "rsync", contract_action="rsync-sync") as lease:
        rows = run_batch(
            ["a", "b"], lambda host: result(host, ok=False, uncertain=True)
        )
        assert rows[1].reason
        lease.exit_code = 5
        lease.outcome = "error"
        identifier = lease.identifier
    status = execution_status()
    assert (
        status["status"] == "recovery-required"
        and status["operation"]["id"] == identifier
    )
    receipt = execution_receipt(identifier)
    assert (
        receipt["result"]["status"] == "recovery-required"
        and receipt["result"]["exit_code"] == 5
    )
    assert receipt["contract"]["stages"][0]["started"] == 1
    with (
        pytest.raises(ValidationError, match="reconciliation"),
        coordinated_execution("cli", "rsync", contract_action="rsync-sync"),
    ):
        pytest.fail("unreconciled operation admitted")
    assert reconcile_execution(identifier)["external_effects_verified"] is False
    assert execution_status()["status"] == "idle"


def test_web_uncertain_batch_retains_reservation_and_partial_results(
    routes, monkeypatch, tmp_path
):
    from dotcli.execution_coordinator import execution_receipt, execution_status
    from dotcli.web.operations_stream import OperationStreamManager

    snapshot = _success_state("rsync sync", "a")
    snapshot.hosts.append(_success_state("rsync sync", "b").hosts[0])
    monkeypatch.setattr(state, "load_operations_state", lambda **kwargs: snapshot)
    monkeypatch.setattr(
        rsync,
        "rsync_sync_result",
        lambda host, **kw: result(host, ok=False, uncertain=True),
    )

    # The native transport marks uncertainty even when the compatibility wrapper
    # returns only a boolean. The mocked result exercises that same boundary.
    def sync(host, **kwargs):
        mark_uncertain()
        return False

    monkeypatch.setattr(state.rsync_service, "rsync_sync", sync)
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH", tmp_path / "jobs.json"
    )
    manager = OperationStreamManager()
    job = manager.start_job(
        action="rsync-sync",
        scope="all",
        dry_run=False,
        selected_hosts=["a", "b"],
        runner=lambda emit: state.run_operation_action_with_stream(
            "rsync-sync", hosts=["a", "b"], dry_run=False, emit=emit
        ),
        inline=True,
    )
    assert job.status == "recovery-required" and not job.terminal_pending
    assert "Not attempted" in job.result_state.result.entries[1].output
    assert execution_status()["operation"]["id"] == job.job_id
    receipt = execution_receipt(job.job_id)
    assert receipt["result"]["status"] == "recovery-required"
    assert receipt["contract"]["stages"][0]["started"] == 1
    manager.acknowledge_recovery(job.job_id)
    assert execution_status()["status"] == "idle"


def test_known_failure_releases_batch_reservation(routes):
    from dotcli.execution_coordinator import coordinated_execution, execution_status

    with coordinated_execution("cli", "rsync", contract_action="rsync-sync") as lease:
        rows = run_batch(["a", "b"], lambda host: result(host, ok=host == "b"))
        assert not rows[0].ok and rows[1].ok
        lease.exit_code = 5
        lease.outcome = "error"
    assert execution_status()["status"] == "idle"


def test_in_progress_git_uncertainty_is_not_terminal_batch_failure():
    from dotcli.execution_coordinator import coordinated_execution, execution_status

    with coordinated_execution("cli", "git", contract_action="git-resolve") as lease:
        # Existing Git conflict/recovery marks a running native step uncertain
        # for cancellation and verifies completion separately.
        mark_uncertain()
        lease.exit_code = 0
    assert execution_status()["status"] == "idle"
