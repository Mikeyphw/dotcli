"""Configured topology is independent of observed deployment state."""

import hashlib
import json
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from dotcli import desired_state, zsh
from dotcli.config_revisions import (
    ConfigurationConflict,
    configuration_revision_scope,
    verify_configuration_snapshot,
)
from dotcli.runtime_context import RuntimeContext, runtime_scope
from dotcli.services import symlinks
from dotcli.web.app import create_app


@pytest.fixture
def ctx(tmp_path):
    runtime = RuntimeContext.capture(
        {
            "HOME": str(tmp_path / "home"),
            "DOTCLI_REPO_ROOT": str(tmp_path / "repo"),
            "DOTCLI_HOST": "phone",
            "DOTCLI_SHELL_CONTEXT": "user",
        }
    )
    runtime.home.mkdir()
    (runtime.dotfiles / "bin").mkdir(parents=True)
    write(runtime, "bin/hosts.yaml", {"phone": {}, "other": {"enabled": False}})
    write(runtime, "bin/tools.yaml", {"tools": {}})
    return runtime


def write(ctx, name, value):
    path = ctx.dotfiles / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))
    return path


def snapshot(ctx, host="phone", context="user"):
    with runtime_scope(ctx):
        return desired_state.compile_desired_state(host, context)


def read(ctx, host="phone", context="user"):
    return snapshot(ctx, host, context).as_dict()


def inventory(ctx):
    return {
        str(p.relative_to(ctx.dotfiles)): p.read_bytes()
        for p in ctx.dotfiles.rglob("*")
        if p.is_file() and not p.is_symlink()
    }


def test_mapping_intent_native_parity_and_declared_modes(ctx):
    config = {
        "common": {
            "bin/a": {"target": ".local/bin/a", "executable": True},
            "bin/b": {"target": ".local/bin/b", "exclude_hosts": ["phone"]},
            "conf": {"target": ".config/test", "type": "dir"},
        },
        "hosts": {
            "phone": {
                "files": {"bin/c": {"target": ".local/bin/c", "executable": False}}
            }
        },
    }
    write(ctx, "bin/dotclirc.yaml", config)
    value = read(ctx)
    assert value["status"] == "valid", value
    native = symlinks.plan_symlinks(
        config, target_hosts=["phone"], dotfiles_dir=ctx.dotfiles, home_dir=ctx.home
    )["phone"]
    assert {(r["source"], r["target"], r["source_type"]) for r in value["links"]} == {
        (
            s.source.relative_to(ctx.dotfiles).as_posix(),
            s.target.relative_to(ctx.home).as_posix(),
            s.file_type,
        )
        for s in native
    }
    links = {r["target"]: r for r in value["links"]}
    assert links[".local/bin/a"]["executable"] is True
    assert links[".local/bin/c"]["executable"] is False
    assert links[".config/test"]["executable"] is None
    assert links[".config/test"]["executable_policy"] == "infer_from_source"
    assert links[".config/test"]["provenance"] == "bin/dotclirc.yaml"
    assert not ctx.state.exists()


def test_no_deployment_observation_or_mutation(ctx, monkeypatch):
    write(ctx, "bin/dotclirc.yaml", {"common": {"bin/a": {"target": "a"}}})
    write(
        ctx,
        "bin/tools.yaml",
        {"tools": {"absent": {"detect": {"command": "not-installed"}}}},
    )
    write(
        ctx,
        "bin/zsh_plugins.yaml",
        {
            "mode": "groups",
            "default_group": "g",
            "groups": {
                "g": {
                    "order": 1,
                    "plugins": [
                        {
                            "plugin": "x/y",
                            "order": 1,
                            "detect": {"env": {"PRIVATE_TEST": "canary"}},
                        }
                    ],
                }
            },
        },
    )

    def forbidden(*args, **kwargs):
        pytest.fail("live availability or source executable probe was invoked")

    monkeypatch.setattr(zsh, "_tool_detected", forbidden)
    monkeypatch.setattr(zsh, "_plugin_detected", forbidden)
    monkeypatch.setattr(zsh, "_plugin_env_matches", forbidden)
    monkeypatch.setattr(symlinks, "is_executable_target", forbidden)
    monkeypatch.setattr(symlinks, "show_executable_hint", forbidden)
    before = inventory(ctx)
    first = read(ctx)
    assert first["status"] == "valid", first
    assert first["tools"][0]["id"] == "absent"
    assert first["plugins"][0]["id"] == "x/y"
    assert first["plugins"][0]["detection_conditions"] == ["env"]
    assert inventory(ctx) == before and not ctx.state.exists()
    (ctx.home / "a").symlink_to(ctx.home / "missing")
    source = write(ctx, "common/bin/a", "not a manifest")
    source.chmod(0o755)
    monkeypatch.setenv("PRIVATE_TEST", "different")
    monkeypatch.setenv("PATH", "")
    assert read(ctx) == first
    assert (ctx.home / "a").is_symlink() and not ctx.state.exists()
    assert "canary" not in json.dumps(first)


def test_canonical_fingerprint_and_immutable_snapshot(ctx):
    doc = {"common": {"b": {"target": "b"}, "a": {"target": "a"}}}
    write(ctx, "bin/dotclirc.yaml", doc)
    model = snapshot(ctx)
    first = model.as_dict()
    assert model.status == "valid"
    assert len(model.fingerprint) == 64
    mutated = model.as_dict()
    mutated["links"].clear()
    assert model.as_dict() == first
    unhashed = {k: v for k, v in first.items() if k != "fingerprint"}
    assert (
        hashlib.sha256(
            json.dumps(
                unhashed,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
                allow_nan=False,
            ).encode("ascii")
        ).hexdigest()
        == model.fingerprint
    )
    write(
        ctx,
        "bin/dotclirc.yaml",
        {"common": dict(reversed(list(doc["common"].items())))},
    )
    assert read(ctx) == first
    doc["common"]["a"]["target"] = "a-new"
    write(ctx, "bin/dotclirc.yaml", doc)
    assert snapshot(ctx).fingerprint != model.fingerprint


def test_host_context_and_native_startup_selection(ctx):
    write(
        ctx,
        "bin/dotclirc.yaml",
        {
            "common": {
                "sourcing/a.zsh": {
                    "target": ".a",
                    "category": "sourcing",
                    "contexts": ["user"],
                }
            },
            "hosts": {
                "phone": {
                    "files": {
                        "sourcing/a.zsh": {
                            "target": ".a",
                            "category": "sourcing",
                            "contexts": ["sudo"],
                            "order": 2,
                        }
                    }
                }
            },
        },
    )
    # Avoid a duplicate mapping conflict: shell host overrides concern startup,
    # while independently declared symlink ownership remains visible.
    write(
        ctx,
        "bin/tools.yaml",
        {"tools": {"yes": {"contexts": ["sudo"]}, "no": {"enabled": False}}},
    )
    write(
        ctx,
        "bin/zsh_plugins.yaml",
        {
            "mode": "groups",
            "default_group": "enabled",
            "groups": {
                "enabled": {
                    "order": 1,
                    "contexts": ["sudo"],
                    "plugins": [{"plugin": "owner/yes", "order": 1}],
                },
                "disabled": {
                    "order": 2,
                    "enabled": False,
                    "plugins": [{"plugin": "owner/no", "order": 1}],
                },
            },
        },
    )
    user = read(ctx, host="PHONE")
    admin = read(ctx, context="sudo")
    assert user["runtime"]["host"] == "phone"
    assert not any(r["category"] == "sourcing" for r in user["startup_order"])
    assert {r["id"] for r in admin["tools"]} == {"yes"}
    assert {r["id"] for r in admin["plugins"]} == {"owner/yes"}
    with runtime_scope(ctx):
        from dotcli.execution_coordinator import inspection_scope

        with inspection_scope():
            native = zsh.source_order("phone", "sudo")
    assert [
        (r["id"], r["category"], r["phase"], r["order"]) for r in admin["startup_order"]
    ] == [
        (r["logical_name"], r["category"], r["phase_public"], r["order"])
        for r in native
    ]
    assert read(ctx, host="other")["runtime"]["host_enabled"] is False
    assert read(ctx, host="missing")["status"] == "not_found"
    assert read(ctx, host="../../bad")["status"] == "invalid"
    assert read(ctx, context="../../bad")["status"] == "invalid"


def test_conflicts_report_exact_owners_and_nested_links(ctx):
    write(
        ctx,
        "bin/dotclirc.yaml",
        {
            "common": {
                "a": {"target": ".config/test"},
                "b": {"target": ".config/test/nested"},
            },
            "hosts": {"phone": {"files": {"c": {"target": ".config/test"}}}},
        },
    )
    write(
        ctx,
        "bin/aliases.yaml",
        {
            "aliases": {
                "one": {"name": "same", "scope": "common", "value": "private-one"},
                "two": {
                    "name": "same",
                    "scope": "host",
                    "host": "phone",
                    "value": "private-two",
                },
            }
        },
    )
    write(
        ctx,
        "bin/binaries.yaml",
        {
            "binaries": {
                "one": {
                    "scope": "common",
                    "source_path": "common/bin/shared",
                    "target_name": "x",
                },
                "two": {
                    "scope": "common",
                    "source_path": "common/bin/shared",
                    "target_name": "x",
                },
            }
        },
    )
    result = read(ctx)
    assert result["status"] == "conflict", result
    kinds = {r["kind"] for r in result["conflicts"]}
    assert {
        "duplicate_link_target",
        "nested_link_target",
        "overlapping_shell_declaration",
        "duplicate_asset_target",
        "duplicate_asset_source",
    } <= kinds
    assert "private-one" not in json.dumps(result) and "private-two" not in json.dumps(
        result
    )
    assert not ctx.state.exists()


def test_assets_legacy_and_contexts_without_migration(ctx):
    write(
        ctx,
        "bin/binaries.yaml",
        {
            "binaries": {
                "legacy": {
                    "asset_kind": "completion_only",
                    "scope": "common",
                    "target_name": "rg",
                    "kind": "completion",
                    "language": "zsh",
                    "completion": {"path": "common/completions/_rg", "kind": "zsh"},
                },
                "other-bin": {
                    "scope": "host",
                    "host": "other",
                    "source_path": "other/bin/a",
                },
            }
        },
    )
    write(
        ctx,
        "bin/completions.yaml",
        {
            "completions": {
                "root-only": {
                    "scope": "common",
                    "kind": "zsh",
                    "target_name": "root",
                    "source_path": "common/completions/_root",
                    "contexts": ["sudo"],
                }
            }
        },
    )
    before = inventory(ctx)
    user = read(ctx)
    assert user["status"] == "valid", user
    assert user["binaries"] == []
    assert {r["id"] for r in user["completions"]} == {"legacy"}
    assert user["completions"][0]["sources"] == ["bin/binaries.yaml"]
    assert {r["id"] for r in read(ctx, context="sudo")["completions"]} == {
        "legacy",
        "root-only",
    }
    assert {r["id"] for r in read(ctx, host="other")["binaries"]} == {"other-bin"}
    assert inventory(ctx) == before and not ctx.state.exists()


def test_secret_and_command_values_not_in_public_fingerprint(ctx):
    path = write(
        ctx,
        "bin/aliases.yaml",
        {
            "aliases": {
                "a": {"name": "a", "scope": "common", "value": "private-token-A"}
            }
        },
    )
    write(
        ctx,
        "bin/env.yaml",
        {
            "env": {
                "env-a": {
                    "name": "API_TOKEN",
                    "scope": "common",
                    "value": "private-token-B",
                }
            }
        },
    )
    first = read(ctx)
    assert first["status"] == "valid", first
    assert "private-token" not in json.dumps(first)
    assert "private-token" not in repr(snapshot(ctx))
    assert first["fingerprint_scope"] == "public_structural_intent_only"
    path.write_text(
        json.dumps(
            {
                "aliases": {
                    "a": {"name": "a", "scope": "common", "value": "private-token-C"}
                }
            }
        )
    )
    assert read(ctx) == first


def test_enclosing_revision_guard_retains_exact_input_binding(ctx):
    path = write(
        ctx,
        "bin/aliases.yaml",
        {"aliases": {"a": {"name": "a", "scope": "common", "value": "old"}}},
    )
    with runtime_scope(ctx), configuration_revision_scope():
        assert desired_state.compile_desired_state("phone", "user").status == "valid"
        path.write_text(path.read_text().replace("old", "new"))
        with pytest.raises(ConfigurationConflict):
            verify_configuration_snapshot()


def test_mid_compile_manifest_and_fragment_change_refused(ctx, monkeypatch):
    write(ctx, "bin/dotclirc/common.yaml", {"a": {"target": "a"}})
    original = desired_state.verify_configuration_snapshot

    def change():
        write(ctx, "bin/dotclirc/hosts/phone.yaml", {"files": {"b": {"target": "b"}}})
        original()

    monkeypatch.setattr(desired_state, "verify_configuration_snapshot", change)
    result = read(ctx)
    assert (
        result["status"] == "changed"
        and "links" not in result
        and "fingerprint" not in result
    )


def test_invalid_configuration_and_legacy_inputs_sanitized(ctx):
    write(ctx, "bin/dotclirc.json", {"common": {"a": {"target": "a"}}})
    before = inventory(ctx)
    assert read(ctx)["links"][0]["provenance"] == "bin/dotclirc.json"
    assert inventory(ctx) == before
    write(
        ctx,
        "bin/aliases.yaml",
        {"aliases": {"private-token": {"unknown": "private-token"}}},
    )
    result = read(ctx)
    assert result["status"] == "invalid" and result["section"] == "aliases"
    assert "fingerprint" not in result and "private-token" not in json.dumps(result)


def test_cli_web_authenticated_read_only_parity_and_statuses(ctx, monkeypatch):
    env = {
        **os.environ,
        "HOME": str(ctx.home),
        "DOTCLI_REPO_ROOT": str(ctx.repository),
        "DOTFILES": str(ctx.dotfiles),
        "XDG_STATE_HOME": str(ctx.state.parent),
        "DOTCLI_HOST": "phone",
        "DOTCLI_SHELL_CONTEXT": "user",
    }
    argv = [sys.executable, "-m", "dotcli", "config", "desired", "--host"]
    cli = subprocess.run(
        [*argv, "phone", "--context", "user"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(cli.stdout) == read(ctx)
    missing = subprocess.run(
        [*argv, "missing"], env=env, capture_output=True, text=True, check=False
    )
    assert (
        missing.returncode == 3 and json.loads(missing.stdout)["status"] == "not_found"
    )
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", "desired-owner-token")
    for key in (
        "DOTCLI_WEB_ALLOW_REMOTE",
        "DOTCLI_WEB_ALLOWED_HOSTS",
        "DOTCLI_WEB_TRUSTED_PROXY_IPS",
    ):
        monkeypatch.delenv(key, raising=False)
    headers = {"Authorization": "Bearer desired-owner-token"}
    with TestClient(
        create_app(runtime_context=ctx),
        base_url="http://localhost",
        client=("127.0.0.1", 50000),
    ) as client:
        url = "/api/config/desired?host=phone&context=user"
        assert client.get(url).status_code == 401
        response = client.get(url, headers=headers)
        assert response.status_code == 200 and response.json() == json.loads(cli.stdout)
        assert response.headers["cache-control"] == "no-store"
        assert (
            client.get("/api/config/desired?host=missing", headers=headers).status_code
            == 404
        )
        write(
            ctx,
            "bin/dotclirc.yaml",
            {"common": {"a": {"target": "same"}, "b": {"target": "same"}}},
        )
        assert client.get(url, headers=headers).status_code == 409
        write(ctx, "bin/dotclirc.yaml", {"common": {"a": {"target": "../escape"}}})
        assert client.get(url, headers=headers).status_code == 422
    assert not ctx.state.exists()
