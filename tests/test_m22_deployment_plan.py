"""Exact read-only preview and stale precondition regression controls."""

import json
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from dotcli import deployment_plan as planning
from dotcli import paths, shell_assets, zsh
from dotcli.runtime_context import RuntimeContext, runtime_scope
from dotcli.web.app import create_app


@pytest.fixture
def runtime(tmp_path):
    home = tmp_path / "home"
    repo = tmp_path / "repo"
    home.mkdir()
    (repo / "dotfiles/bin").mkdir(parents=True)
    (repo / "dotfiles/common").mkdir()
    ctx = RuntimeContext.capture(
        {
            "HOME": str(home),
            "DOTCLI_REPO_ROOT": str(repo),
            "DOTCLI_HOST": "phone",
            "DOTCLI_SHELL_CONTEXT": "user",
        }
    )
    write(
        ctx,
        "bin/hosts.yaml",
        {"phone": {}, "other": {}, "disabled": {"enabled": False}},
    )
    write(ctx, "bin/tools.yaml", {"tools": {}})
    write(ctx, "bin/dotclirc.yaml", {"common": {"a": {"target": ".a"}}})
    (ctx.dotfiles / "common/a").write_text("configured")
    return ctx


def write(ctx, path, value):
    path = ctx.dotfiles / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))
    return path


def tracked(ctx, owner, records):
    with runtime_scope(ctx):
        base = paths.tracking_dir()
    base.mkdir(parents=True, exist_ok=True)
    file = base / f"{owner}_symlinks.json"
    file.write_text(
        json.dumps(
            {
                "version": 2,
                "host": owner,
                "links": [
                    {
                        "target": str(ctx.home / target),
                        "source": str(ctx.dotfiles / source),
                        "type": "symlink",
                    }
                    for target, source in records
                ],
            },
            indent=2,
        )
        + "\n"
    )
    return file


def snapshot(ctx, host="phone", context="user", **kwargs):
    with runtime_scope(ctx):
        return planning.compile_deployment_plan(host, context, **kwargs)


def report(ctx, **kwargs):
    return snapshot(ctx, **kwargs).as_dict()


def row(value, target, resource="link"):
    return next(
        item
        for item in value["operations"]
        if item["resource"] == resource and item["target"] == target
    )


def test_plan_and_diff_share_fingerprint_and_no_writes(runtime):
    plan = snapshot(runtime)
    value = plan.as_dict()
    assert value["status"] == "valid", value
    assert row(value, ".a")["action"] == "create"
    assert value["mutation_authorized"] is False
    assert value["fingerprint"] == plan.as_dict(diff=True)["fingerprint"]
    assert plan.as_dict(diff=True)["view"] == "diff"
    assert not list(runtime.home.iterdir()) and not runtime.state.exists()
    value["operations"].clear()
    assert row(plan.as_dict(), ".a")["action"] == "create"
    with runtime_scope(runtime):
        plan.require_current()


def test_existing_relative_link_is_kept_and_ownership_adopted(runtime):
    target = runtime.home / ".a"
    target.symlink_to(os.path.relpath(runtime.dotfiles / "common/a", runtime.home))
    plan = snapshot(runtime)
    item = row(plan.as_dict(), ".a")
    assert item["action"] == "keep" and item["reason"] == "record_existing_link"
    assert row(plan.as_dict(diff=True), ".a")["action"] == "keep"
    tracked(runtime, "phone", [(".a", "common/a")])
    value = snapshot(runtime).as_dict(diff=True)
    assert not any(item["target"] == ".a" for item in value["operations"])
    assert not any(item["resource"] == "ownership" for item in value["operations"])


def test_unmanaged_destination_requires_force_and_backup(runtime):
    target = runtime.home / ".a"
    target.write_text("must remain")
    blocked = row(report(runtime), ".a")
    assert (blocked["action"], blocked["backup"]) == ("blocked", "force_required")
    forced = row(report(runtime, force=True), ".a")
    assert (forced["action"], forced["backup"]) == ("replace", "native_move_aside")
    assert target.read_text() == "must remain" and not runtime.state.exists()


def test_owned_replacement_and_stale_shared_or_missing_records(runtime):
    for name in ("old", "shared", "remove"):
        (runtime.dotfiles / f"common/{name}").write_text(name)
    for target, source in [(".a", "old"), (".shared", "shared"), (".remove", "remove")]:
        (runtime.home / target).symlink_to(runtime.dotfiles / f"common/{source}")
    tracked(
        runtime,
        "phone",
        [
            (".a", "common/old"),
            (".shared", "common/shared"),
            (".remove", "common/remove"),
            (".missing", "common/old"),
        ],
    )
    tracked(runtime, "other", [(".shared", "common/shared")])
    value = report(runtime)
    assert row(value, ".a")["action"] == "replace"
    assert row(value, ".a")["backup"] == "transaction_rollback"
    assert row(value, ".shared")["action"] == "release"
    assert row(value, ".remove")["action"] == "remove"
    assert row(value, ".missing")["action"] == "forget"
    assert (runtime.home / ".remove").is_symlink()


def test_shared_live_destination_not_replaced_even_with_force(runtime):
    old = runtime.dotfiles / "common/old"
    old.write_text("old")
    (runtime.home / ".a").symlink_to(old)
    tracked(runtime, "other", [(".a", "common/old")])
    assert (
        row(report(runtime, force=True), ".a")["reason"]
        == "other_host_owns_destination"
    )


def test_stale_record_mismatch_and_unsafe_tracking_path_refused(runtime):
    (runtime.home / ".old").write_text("not owned")
    tracked(runtime, "phone", [(".old", "common/a"), ("../escape", "common/a")])
    value = report(runtime, force=True)
    assert value["status"] == "invalid"
    tracked(runtime, "phone", [(".old", "common/a")])
    assert (
        row(report(runtime, force=True), ".old")["reason"] == "stale_ownership_mismatch"
    )
    assert (runtime.home / ".old").read_text() == "not owned"


def test_symlink_parent_and_special_leaf_are_never_followed(runtime, tmp_path):
    elsewhere = tmp_path / "outside"
    elsewhere.mkdir()
    (elsewhere / "a").write_text("do not touch")
    (runtime.home / ".unsafe").symlink_to(elsewhere, target_is_directory=True)
    write(runtime, "bin/dotclirc.yaml", {"common": {"a": {"target": ".unsafe/a"}}})
    assert (
        row(report(runtime, force=True), ".unsafe/a")["reason"]
        == "unsafe_filesystem_path"
    )
    write(runtime, "bin/dotclirc.yaml", {"common": {"a": {"target": ".fifo"}}})
    os.mkfifo(runtime.home / ".fifo")
    assert (
        row(report(runtime, force=True), ".fifo")["reason"]
        == "unsupported_destination_type"
    )
    assert (elsewhere / "a").read_text() == "do not touch"


def test_source_mode_and_missing_source_preconditions(runtime):
    source = runtime.dotfiles / "common/a"
    source.write_text("#!/bin/sh\n")
    source.chmod(0o600)
    write(
        runtime,
        "bin/dotclirc.yaml",
        {"common": {"a": {"target": ".a", "executable": True}}},
    )
    assert row(report(runtime), ".a")["source_mode_changes"] == ["common/a"]
    assert source.stat().st_mode & 0o777 == 0o600
    source.unlink()
    assert row(report(runtime), ".a")["reason"] == "source_missing"


def test_directory_payload_preview_matches_native_executable_policy(runtime):
    payload = runtime.dotfiles / "common/bin"
    payload.mkdir()
    script = payload / "tool"
    script.write_text("#!/bin/sh\n")
    script.chmod(0o600)
    (payload / "README.md").write_text("documentation")
    write(
        runtime,
        "bin/dotclirc.yaml",
        {"common": {"bin": {"type": "dir", "target": ".local/bin/common"}}},
    )
    assert row(report(runtime), ".local/bin/common")["source_mode_changes"] == [
        "common/bin/tool"
    ]
    script.write_text("not executable")
    assert (
        row(report(runtime), ".local/bin/common")["reason"]
        == "invalid_executable_payload"
    )


def test_stale_plan_detects_destination_source_and_tracking_changes(runtime):
    first = snapshot(runtime)
    (runtime.home / ".a").write_text("raced")
    with runtime_scope(runtime), pytest.raises(planning.StaleDeploymentPlan):
        first.require_current()
    (runtime.home / ".a").unlink()
    second = snapshot(runtime)
    (runtime.dotfiles / "common/a").write_text("changed content")
    with runtime_scope(runtime), pytest.raises(planning.StaleDeploymentPlan):
        second.require_current()
    third = snapshot(runtime)
    tracked(runtime, "other", [])
    with runtime_scope(runtime), pytest.raises(planning.StaleDeploymentPlan):
        third.require_current()


def test_private_input_change_stale_even_when_public_fingerprint_equal(runtime):
    manifest = write(
        runtime,
        "bin/aliases.yaml",
        {"aliases": {"a": {"name": "a", "scope": "common", "value": "PRIVATE_FIRST"}}},
    )
    first = snapshot(runtime)
    manifest.write_text(manifest.read_text().replace("PRIVATE_FIRST", "PRIVATE_SECOND"))
    second = snapshot(runtime)
    assert first.as_dict()["fingerprint"] == second.as_dict()["fingerprint"]
    assert "PRIVATE_" not in json.dumps(first.as_dict()) + repr(first)
    with runtime_scope(runtime), pytest.raises(planning.StaleDeploymentPlan):
        first.require_current()


def test_mid_observation_race_returns_changed(runtime, monkeypatch):
    original = planning._Observations.verify

    def changed(self):
        (runtime.home / ".a").write_text("raced")
        original(self)

    monkeypatch.setattr(planning._Observations, "verify", changed)
    value = report(runtime)
    assert value["status"] == "changed" and "operations" not in value


def test_generated_native_preview_and_private_outputs(runtime, monkeypatch):
    write(
        runtime,
        "bin/aliases.yaml",
        {
            "aliases": {
                "a": {"name": "a", "scope": "common", "value": "DO_NOT_DISCLOSE"}
            }
        },
    )
    write(
        runtime,
        "bin/env.yaml",
        {
            "env": {
                "token": {"name": "API_TOKEN", "scope": "common", "secret_ref": "token"}
            }
        },
    )

    def prohibited(*args, **kwargs):
        raise AssertionError("secret store must not be decrypted")

    monkeypatch.setattr(shell_assets, "load_env_secrets", prohibited)
    with runtime_scope(runtime):
        alias = shell_assets._generated_asset_file("phone", "user", "common", "alias")
        env = shell_assets._generated_asset_file("phone", "user", "common", "env")
        alias.parent.mkdir(parents=True)
        alias.write_text(
            shell_assets.render_shell_assets("phone", "user", write=False)[
                "common-aliases.sh"
            ]
        )
        alias.chmod(0o600)
        env.write_text(
            "# Generated by dotcli. Do not edit.\nexport API_TOKEN=PRIVATE_VALUE\n"
        )
        env.chmod(0o600)
    value = report(runtime)
    assert value["status"] == "valid", value
    assert (
        row(value, alias.relative_to(runtime.home).as_posix(), "generated")["action"]
        == "keep"
    )
    assert (
        row(value, env.relative_to(runtime.home).as_posix(), "generated")["action"]
        == "render_required"
    )
    assert "PRIVATE_VALUE" not in json.dumps(
        value
    ) and "DO_NOT_DISCLOSE" not in json.dumps(value)
    assert not runtime.state.exists()
    alias.write_text("unmanaged content")
    assert (
        row(
            report(runtime, force=True),
            alias.relative_to(runtime.home).as_posix(),
            "generated",
        )["reason"]
        == "unmanaged_generated_destination"
    )


def test_generated_destination_collision_blocks_both_claims(runtime):
    target = ".config/dotcli/generated/zsh/current.zsh"
    write(runtime, "bin/dotclirc.yaml", {"common": {"a": {"target": target}}})
    value = report(runtime)
    assert value["status"] == "conflict"
    assert row(value, target)["reason"] == "overlapping_deployment_destination"
    assert (
        row(value, target, "generated")["reason"]
        == "overlapping_deployment_destination"
    )


def test_missing_disabled_or_remote_host_and_desired_conflict(runtime):
    assert report(runtime, host="missing")["status"] == "not_found"
    assert report(runtime, host="other")["status"] == "conflict"
    assert report(runtime, host="disabled")["status"] == "conflict"
    write(
        runtime,
        "bin/dotclirc.yaml",
        {"common": {"a": {"target": ".a"}, "b": {"target": ".a"}}},
    )
    value = report(runtime)
    assert value["status"] == "conflict" and "operations" not in value


def test_cli_web_parity_auth_and_no_admission(runtime, monkeypatch):
    environment = {
        **os.environ,
        "HOME": str(runtime.home),
        "DOTCLI_REPO_ROOT": str(runtime.repository),
        "DOTFILES": str(runtime.dotfiles),
        "XDG_STATE_HOME": str(runtime.state.parent),
        "DOTCLI_HOST": "phone",
        "DOTCLI_SHELL_CONTEXT": "user",
    }
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", "m22-test-owner")
    for key in (
        "DOTCLI_WEB_ALLOW_REMOTE",
        "DOTCLI_WEB_ALLOWED_HOSTS",
        "DOTCLI_WEB_TRUSTED_PROXY_IPS",
    ):
        monkeypatch.delenv(key, raising=False)
    headers = {"Authorization": "Bearer m22-test-owner"}
    with TestClient(
        create_app(runtime_context=runtime),
        base_url="http://localhost",
        client=("127.0.0.1", 50000),
    ) as client:
        for view in ("plan", "diff"):
            command = [
                sys.executable,
                "-m",
                "dotcli",
                view,
                "--host",
                "phone",
                "--context",
                "user",
            ]
            cli = subprocess.run(
                command, env=environment, capture_output=True, text=True, check=True
            )
            url = f"/api/deployment/{view}?host=phone&context=user"
            assert client.get(url).status_code == 401
            response = client.get(url, headers=headers)
            assert response.status_code == 200, response.text
            assert response.json() == json.loads(cli.stdout)
            assert response.headers["cache-control"] == "no-store"
        (runtime.home / ".a").write_text("unmanaged")
        assert (
            client.get("/api/deployment/plan?host=phone", headers=headers).status_code
            == 409
        )
        assert (
            client.get(
                "/api/deployment/plan?host=phone&force=true", headers=headers
            ).status_code
            == 200
        )
        assert (
            client.get("/api/deployment/diff?host=missing", headers=headers).status_code
            == 404
        )
    assert not runtime.state.exists()


def test_observed_compinit_matches_native_with_local_links(runtime):
    root = runtime.dotfiles / "common/completions"
    root.mkdir()
    (root / "_one").write_text("#compdef one\n")
    (root / "nested").mkdir()
    (root / "nested/_two").write_text("#compdef two\n")
    (root / "_alias").symlink_to(root / "_one")
    (runtime.home / ".completions").mkdir()
    (runtime.home / ".completions/common").symlink_to(root)
    with runtime_scope(runtime):
        observed = planning._Observations()
        assert (
            planning._observed_compinit(runtime, observed)
            == zsh._compinit_fingerprint()
        )
        (root / "_one").write_text("#compdef changed\n")
        with pytest.raises(planning.StaleDeploymentPlan):
            observed.verify()


def test_external_completion_input_explicitly_deferred(runtime, tmp_path):
    outside = tmp_path / "unmanaged"
    outside.mkdir()
    (outside / "_foreign").write_text("never traverse")
    (runtime.home / ".completions").mkdir()
    (runtime.home / ".completions/common").symlink_to(outside)
    value = report(runtime)
    assert value["status"] == "valid", value
    deferred = [
        r
        for r in value["operations"]
        if r.get("reason") == "completion_inputs_require_safe_runtime_render"
    ]
    assert len(deferred) == 1 and deferred[0]["action"] == "render_required"
    assert "never traverse" not in json.dumps(value)
    assert not runtime.state.exists()


def test_hardlinked_executable_never_chmod_on_new_plan(runtime):
    write(
        runtime,
        "bin/dotclirc.yaml",
        {"common": {"a": {"target": ".a", "executable": True}}},
    )
    source = runtime.dotfiles / "common/a"
    source.chmod(0o600)
    os.link(source, source.with_name("same-inode"))
    assert row(report(runtime), ".a")["reason"] == "hardlinked_executable_source"
    (runtime.home / ".a").symlink_to(source)
    # M24 converges executable mode even for existing links. Hard links
    # must now block that convergence rather than advertise a matching plan.
    item = row(report(runtime), ".a")
    assert item["action"] == "blocked"
    assert item["reason"] == "hardlinked_executable_source"
    assert source.stat().st_mode & 0o777 == 0o600
