"""Cross-interface contract regressions for the cumulative M20 repair."""

from types import SimpleNamespace

import pytest

from dotcli import git, rsync
from dotcli.errors import ValidationError
from dotcli.execution_coordinator import coordinated_execution, execution_receipt
from dotcli.subprocess_supervision import SupervisionError, SupervisionTimeout
from dotcli.web import state
from dotcli.web.operations_stream import OperationStreamManager
from tests.test_ov09_web_backend_operation_model import _success_state


@pytest.mark.parametrize(
    "action,local_ok,remote_ok",
    [
        ("push", False, True),
        ("push", True, False),
        ("push", True, True),
        ("pull", True, False),
        ("pull", False, True),
        ("pull", True, True),
    ],
)
def test_ordered_git_cli_web_receipts(
    monkeypatch, tmp_path, action, local_ok, remote_ok
):
    calls = []

    def local(**kwargs):
        calls.append("local")
        return local_ok

    def remote(host, command, *args, **kwargs):
        calls.append(host)
        assert ("git pull" if action == "push" else "git push") in command
        return remote_ok or host == "beta"

    monkeypatch.setattr(
        git, "get_hosts", lambda: ["current", "alpha", "beta", "chroot"]
    )
    monkeypatch.setattr(git, "get_host", lambda: "current")
    monkeypatch.setattr(git, "is_chroot_host", lambda host: host == "chroot")
    monkeypatch.setattr(
        rsync,
        "_load_hosts_config",
        lambda: {
            name: {"ssh_host": name} for name in ("current", "alpha", "beta", "chroot")
        },
    )
    monkeypatch.setattr(git, "git_" + action, local)
    monkeypatch.setattr(git, "rsync_exec", remote)
    monkeypatch.setattr(rsync, "rsync_exec", remote)
    monkeypatch.setattr(
        state, "load_operations_state", lambda **kw: _success_state("git " + action)
    )
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH",
        tmp_path / "history.json",
    )
    canonical = "git-" + action
    args = SimpleNamespace(all=True, dry_run=False, verbose=False)
    with coordinated_execution("cli", "git", contract_action=canonical) as lease:
        result = getattr(git, "git_" + action + "_main")(args)
        lease.exit_code = result.exit_code
        lease.outcome = "success" if result.ok else "error"
        cli_id = lease.identifier
    expected = (
        (["local"] if not local_ok else ["local", "alpha", "beta"])
        if action == "push"
        else ["alpha", "beta", "local"]
    )
    assert calls == expected
    calls.clear()
    job = OperationStreamManager().start_job(
        action=canonical,
        scope="all",
        dry_run=False,
        selected_hosts=["alpha", "beta"],
        runner=lambda emit: state.run_operation_action_with_stream(
            canonical, git_remote=True, all_hosts=True, dry_run=False, emit=emit
        ),
        inline=True,
    )
    assert calls == expected
    cli, web = execution_receipt(cli_id), execution_receipt(job.job_id)
    assert cli["contract"] == web["contract"]
    assert cli["result"] == web["result"]


def test_explicit_git_target_precedence_and_refusal(monkeypatch):
    monkeypatch.setattr(git, "get_hosts", lambda: ["alpha", "beta"])
    assert state._resolve_git_operation_targets(
        "git-push", ["alpha", "alpha"], True
    ) == ["alpha"]
    with pytest.raises(ValidationError):
        state._resolve_git_operation_targets("git-push", ["alpha", "missing"], False)


def test_rsync_target_validation_and_deduplication(monkeypatch):
    snapshot = _success_state("rsync sync", "current")
    snapshot.hosts.extend(
        [_success_state("rsync sync", host).hosts[0] for host in ["alpha", "beta"]]
    )
    monkeypatch.setattr(state, "get_host", lambda: "current")
    assert state._resolve_rsync_operation_targets(snapshot, [], None, True) == [
        "alpha",
        "beta",
    ]
    assert state._resolve_rsync_operation_targets(
        snapshot, ["alpha", "alpha"], None, False
    ) == ["alpha"]
    with pytest.raises(ValidationError):
        state._resolve_rsync_operation_targets(
            snapshot, ["alpha", "missing"], None, False
        )


def test_offline_rsync_exec_cli_web_receipts(monkeypatch, tmp_path):
    monkeypatch.setattr(rsync, "get_hosts", lambda: ["alpha"])
    monkeypatch.setattr(rsync, "is_termux_related_host", lambda host: False)
    monkeypatch.setattr(
        rsync, "_load_hosts_config", lambda: {"alpha": {"ssh_host": "alpha"}}
    )

    def offline(cmd, *, host, timeout, mutating):
        assert cmd[-1] == "date" and not mutating, "offline host must not be invoked"
        return rsync.TransportResult(
            False, host, tuple(cmd), classification="connectivity"
        )

    monkeypatch.setattr(rsync, "_run_transport_command", offline)
    monkeypatch.setattr(
        state,
        "load_operations_state",
        lambda **kw: _success_state("rsync exec", "alpha"),
    )
    monkeypatch.setattr(
        "dotcli.web.operations_stream.OPERATIONS_HISTORY_PATH",
        tmp_path / "history.json",
    )
    args = SimpleNamespace(
        all=False,
        host="alpha",
        remote_command="private-command",
        dry_run=False,
        verbose=False,
    )
    with coordinated_execution("cli", "rsync", contract_action="rsync-exec") as lease:
        result = rsync.rsync_exec_main(args)
        lease.exit_code = result.exit_code
        lease.outcome = "error"
        cli_id = lease.identifier
    job = OperationStreamManager().start_job(
        action="rsync-exec",
        scope="alpha",
        dry_run=False,
        selected_hosts=["alpha"],
        runner=lambda emit: state.run_operation_action_with_stream(
            "rsync-exec",
            hosts=["alpha"],
            command="private-command",
            dry_run=False,
            emit=emit,
        ),
        inline=True,
    )
    cli, web = execution_receipt(cli_id), execution_receipt(job.job_id)
    assert cli["contract"] == web["contract"]
    assert cli["result"] == web["result"]
    assert web["result"]["exit_code"] == 5
    assert "private-command" not in str(job.snapshot())


@pytest.mark.parametrize("recovery", [False, True])
def test_confidential_timeout_retains_recovery_state(recovery):
    def fail():
        raise SupervisionTimeout(
            ["private-command"],
            1,
            output="secret",
            stderr="secret",
            recovery_required=recovery,
        )

    with pytest.raises(SupervisionError) as caught:
        state._capture_service_call(fail, confidential_output=True)
    assert caught.value.recovery_required is recovery
    assert "secret" not in str(caught.value)
    assert "private-command" not in str(caught.value)


def test_symlink_host_work_units_match_between_interfaces(tmp_path):
    from dotcli.services.symlinks import SymlinkSpec, apply_symlink_plan

    receipts = []
    for interface in ("cli", "web"):
        root = tmp_path / interface
        root.mkdir()
        source = root / "source"
        source.write_text("managed")
        destination = root / "unmanaged"
        destination.write_text("preserve")
        target = root / "new-link"
        plan = {
            "alpha": [
                SymlinkSpec(
                    "alpha", "alpha", "source", source, target, "file", False, False
                )
            ],
            "beta": [
                SymlinkSpec(
                    "beta", "beta", "source", source, destination, "file", False, False
                )
            ],
        }
        with coordinated_execution(
            interface, "symlinks", contract_action="symlinks-apply"
        ) as lease:
            result = apply_symlink_plan(plan, tracking_base=root / "tracking")
            assert not result["ok"]
            lease.exit_code = 5
            lease.outcome = "error"
        assert target.is_symlink()
        assert destination.read_text() == "preserve"
        receipts.append(execution_receipt(lease.identifier))
    assert receipts[0]["contract"] == receipts[1]["contract"]
    assert receipts[0]["result"] == receipts[1]["result"]
    assert receipts[0]["contract"]["stages"] == [
        {
            "kind": "local",
            "planned": 2,
            "started": 2,
            "succeeded": 1,
            "failed": 1,
            "interrupted": 0,
        }
    ]
