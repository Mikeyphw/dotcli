"""Local execution plans record actual work, including partial failure."""

import inspect
import json
from types import SimpleNamespace

import pytest
from rich.console import Console

from dotcli import builder
from dotcli.cli import dispatch, interaction
from dotcli.cli.parser import build_parser
from dotcli.execution_coordinator import coordinated_execution, execution_receipt
from dotcli.execution_progress import (
    cli_contract_action,
    declare_plan,
    local_operation,
    local_unit,
    valid_contract,
)
from dotcli.results import OperationResult


def _bindings(handler, **overrides):
    def unexpected(*args, **kwargs):
        pytest.fail("unexpected handler dependency")

    result = {
        key: unexpected
        for key, parameter in inspect.signature(handler).parameters.items()
        if parameter.kind == parameter.KEYWORD_ONLY
    }
    result.update(
        console=Console(quiet=True),
        parser=build_parser().parser,
        resolve_runtime=lambda *args: {"host": "host-a", "context": "user"},
        guarded=lambda call, *args, **kwargs: call(*args, **kwargs),
        pick_or_prompt_name=lambda name, **kwargs: name,
    )
    result.update(overrides)
    return {
        key: value
        for key, value in result.items()
        if key in inspect.signature(handler).parameters
    }


def _stage(lease):
    contract = execution_receipt(lease.identifier)["contract"]
    assert valid_contract(contract)
    return contract["stages"][0]


@pytest.mark.parametrize(
    "argv,action",
    [
        (["bin", "remove", "private-name"], "bin-remove"),
        (["completion", "generate", "private-name"], "completion-generate"),
        (["zsh", "groups", "enable", "core"], "zsh-groups-enable"),
        (["zsh", "hook", "install"], "zsh-hook-install"),
        (["env", "secrets", "contain", "--yes"], "env-secrets-contain"),
        (["alias", "remove", "private-name"], "alias-remove"),
        (["tool", "remove", "private-name"], "tool-remove"),
        (["host", "edit"], "host-edit"),
    ],
)
def test_parser_maps_local_contract(argv, action):
    args = build_parser().parser.parse_args(argv)
    assert cli_contract_action(args) == action


def test_composite_unit_owns_nested_plan():
    with coordinated_execution("cli", "apply", contract_action="apply") as lease:
        declare_plan(("local", 2))
        local_unit(local_operation, lambda: None)
        local_unit(lambda: None)
    assert _stage(lease) == {
        "kind": "local",
        "planned": 2,
        "started": 2,
        "succeeded": 2,
        "failed": 0,
        "interrupted": 0,
    }


def test_prune_records_failed_and_successful_files(tmp_path, monkeypatch):
    paths = [tmp_path / name for name in ("private-a.bak", "private-b.bak")]
    for path in paths:
        path.touch()
    original = type(paths[0]).unlink

    def unlink(path, *args, **kwargs):
        if path == paths[0]:
            raise PermissionError("private failure")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(type(paths[0]), "unlink", unlink)
    with coordinated_execution("cli", "prune", contract_action="prune") as lease:
        result = interaction.prune_backups(tmp_path, quiet=True)
        lease.exit_code = result.exit_code
        lease.outcome = "error"
    assert not result.ok and paths[0].exists() and not paths[1].exists()
    assert _stage(lease) == {
        "kind": "local",
        "planned": 2,
        "started": 2,
        "succeeded": 1,
        "failed": 1,
        "interrupted": 0,
    }
    assert "private" not in json.dumps(execution_receipt(lease.identifier))


@pytest.mark.parametrize("failure", [False, True])
def test_zsh_group_render_follows_mutation(failure):
    calls = []

    def change(*args, **kwargs):
        calls.append("mutation")
        return {"group": "core"}

    def render(*args, **kwargs):
        calls.append("render")
        if failure:
            raise OSError("render failed")

    handler = dispatch.handle_zsh_command
    args = build_parser().parser.parse_args(["zsh", "groups", "enable", "core"])
    kwargs = _bindings(handler, set_group_enabled_fn=change, render_zsh_fn=render)
    with coordinated_execution(
        "cli", "zsh", contract_action=cli_contract_action(args)
    ) as lease:
        if failure:
            with pytest.raises(OSError):
                handler(args, **kwargs)
            lease.exit_code = 5
            lease.outcome = "error"
        else:
            handler(args, **kwargs)
    assert calls == ["mutation", "render"]
    assert _stage(lease) == {
        "kind": "local",
        "planned": 2,
        "started": 2,
        "succeeded": 1 if failure else 2,
        "failed": 0,
        "interrupted": int(failure),
    }


@pytest.mark.parametrize("failure", [False, True])
def test_apply_reconciles_even_on_healthy_generation_cache(
    tmp_path, monkeypatch, failure
):
    from dotcli import symlinks, zsh

    calls = []
    monkeypatch.setattr(builder, "get_hosts", lambda **kwargs: ["host-a"])
    monkeypatch.setattr(builder, "_selected_host", lambda *args: "host-a")
    monkeypatch.setattr(builder, "state_file", lambda *args: tmp_path / "state.json")
    monkeypatch.setattr(
        builder, "migrate_legacy_builder_state", lambda *args: calls.append("prepare")
    )
    monkeypatch.setattr(builder, "should_build_for_hosts", lambda *args: False)
    monkeypatch.setattr(
        symlinks,
        "create_symlinks",
        lambda **kwargs: calls.append("links")
        or (
            OperationResult.failure("failed")
            if failure
            else OperationResult.success("ok")
        ),
    )
    monkeypatch.setattr(
        zsh, "startup_doctor", lambda *args: calls.append("doctor") or []
    )
    args = SimpleNamespace(dry_run=False, quiet=True, for_host="host-a")
    with coordinated_execution("cli", "apply", contract_action="apply") as lease:
        if failure:
            from dotcli.errors import ExternalServiceError

            with pytest.raises(ExternalServiceError, match="failed"):
                builder.apply_main(args)
            lease.exit_code = 5
            lease.outcome = "error"
        else:
            assert builder.apply_main(args) == {
                "host": "host-a",
                "generated": False,
                "applied": True,
            }
    assert calls[-1:] == ["links"] if failure else calls[-2:] == ["links", "doctor"]
    assert _stage(lease) == {
        "kind": "local",
        "planned": 3,
        "started": 2 if failure else 3,
        "succeeded": 1 if failure else 3,
        "failed": int(failure),
        "interrupted": 0,
    }


def test_binary_add_editor_failure_preserves_committed_unit():
    handler = dispatch.handle_bin_command
    args = build_parser().parser.parse_args(
        ["bin", "add", "private-name", "--interpreter", "bash"]
    )
    calls = []

    def add(*args, **kwargs):
        calls.append("add")
        return {"path": "private-path", "name": "private-name"}

    def edit(*args):
        calls.append("edit")
        raise OSError("private-editor-error")

    kwargs = _bindings(handler, add_binary_fn=add, open_in_editor=edit)
    with (
        pytest.raises(OSError),
        coordinated_execution(
            "cli", "bin", contract_action=cli_contract_action(args)
        ) as lease,
    ):
        handler(args, **kwargs)
    assert calls == ["add", "edit"]
    assert _stage(lease) == {
        "kind": "local",
        "planned": 2,
        "started": 2,
        "succeeded": 1,
        "failed": 0,
        "interrupted": 1,
    }
    assert "private" not in json.dumps(execution_receipt(lease.identifier))
