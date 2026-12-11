"""Effective inspection uses native selectors without mutation or secret reads."""

import json
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from dotcli import effective_config as effective
from dotcli import shell_assets, zsh
from dotcli.config_io import load_yaml
from dotcli.config_revisions import (
    ConfigurationConflict,
    configuration_revision_scope,
    verify_configuration_snapshot,
)
from dotcli.runtime_context import RuntimeContext, runtime_scope
from dotcli.web.app import create_app


@pytest.fixture
def ctx(tmp_path):
    context = RuntimeContext.capture(
        {
            "HOME": str(tmp_path / "home"),
            "DOTCLI_REPO_ROOT": str(tmp_path / "repo"),
            "DOTCLI_HOST": "phone",
            "DOTCLI_SHELL_CONTEXT": "user",
        }
    )
    (context.dotfiles / "bin").mkdir(parents=True)
    context.home.mkdir()
    (context.dotfiles / "bin/hosts.yaml").write_text(
        "phone: {enabled: true}\nother: {enabled: false}\n"
    )
    (context.dotfiles / "bin/tools.yaml").write_text("tools: {}\n")
    return context


def write(ctx, name, data):
    path = ctx.dotfiles / name
    path.parent.mkdir(parents=True, exist_ok=True)
    # JSON is valid YAML and avoids using a mutation helper for fixtures.
    path.write_text(json.dumps(data))
    return path


def report(ctx, host="phone", context="user"):
    with runtime_scope(ctx):
        return effective.inspect_effective_configuration(host, context)


def inventory(ctx):
    return {
        p.relative_to(ctx.dotfiles).as_posix(): p.read_bytes()
        for p in ctx.dotfiles.rglob("*")
        if p.is_file()
    }


def test_fragment_provenance_and_native_mapping_parity(ctx):
    write(
        ctx,
        "bin/dotclirc/common.yaml",
        {
            "bin/a": {"target": ".local/bin/a"},
            "bin/b": {"target": ".local/bin/b", "exclude_hosts": ["phone"]},
        },
    )
    write(
        ctx,
        "bin/dotclirc/hosts/phone.yaml",
        {"files": {"bin/c": {"target": ".local/bin/c"}}},
    )
    write(
        ctx,
        "bin/dotclirc/hosts/other.yaml",
        {"files": {"bin/d": {"target": ".local/bin/d"}}},
    )
    write(
        ctx,
        ".dotignore.yaml",
        {"common": {"mapping": ["a"]}, "hosts": {"phone": {"mapping": ["b"]}}},
    )
    before = inventory(ctx)
    value = report(ctx)
    assert value["status"] == "valid", value
    assert [(r["source"], r["target"], r["provenance"]) for r in value["mappings"]] == [
        ("common/bin/a", ".local/bin/a", "bin/dotclirc/common.yaml"),
        ("phone/bin/c", ".local/bin/c", "bin/dotclirc/hosts/phone.yaml"),
    ]
    assert value["ignore_counts"]["mapping"] == [
        {"scope": "common", "count": 1},
        {"scope": "phone", "count": 1},
    ]
    assert inventory(ctx) == before and not ctx.state.exists()


def test_legacy_sources_are_read_only(ctx):
    legacy = write(
        ctx,
        "bin/dotclirc.json",
        {"common": {"bin/tool": ".local/bin/tool"}, "hosts": {"phone": {}}},
    )
    before = inventory(ctx)
    value = report(ctx)
    assert value["status"] == "valid", value
    assert value["sources"]["dotclirc"]["sources"] == ["bin/dotclirc.json"]
    assert value["mappings"][0]["provenance"] == "bin/dotclirc.json"
    assert legacy.exists() and inventory(ctx) == before and not ctx.state.exists()


def test_collision_refused_not_silently_overridden(ctx):
    write(
        ctx,
        "bin/dotclirc.yaml",
        {
            "common": {"a": {"target": "same"}},
            "hosts": {"phone": {"files": {"b": {"target": "same"}}}},
        },
    )
    result = report(ctx)
    assert result["status"] == "conflict"
    assert result["mapping_conflicts"] == [
        {"target": "same", "reason": "multiple_mapping_sources"}
    ]
    assert len(result["mappings"]) == 2


def test_startup_host_precedence_and_context_filter(ctx):
    common = {
        "sourcing/a.zsh": {"target": "a.zsh", "category": "sourcing", "order": 1},
        "sourcing/b.zsh": {"target": "b.zsh", "category": "sourcing", "order": 2},
    }
    host = {
        "sourcing/a.zsh": {
            "target": "host-a.zsh",
            "category": "sourcing",
            "contexts": ["user"],
            "order": 3,
        }
    }
    write(ctx, "bin/dotclirc/common.yaml", common)
    write(ctx, "bin/dotclirc/hosts/phone.yaml", {"files": host})
    result = report(ctx)
    assert result["status"] == "valid", result
    rows = [r for r in result["startup_order"] if r["category"] == "sourcing"]
    assert [r["id"] for r in rows] == ["sourcing/b.zsh", "sourcing/a.zsh"]
    assert rows[1]["sources"] == ["bin/dotclirc/hosts/phone.yaml"]
    assert result["startup_host_overrides"] == ["sourcing/a.zsh"]
    result = report(ctx, context="sudo")
    assert [
        r["id"] for r in result["startup_order"] if r["category"] == "sourcing"
    ] == ["sourcing/b.zsh"]


def test_shell_selections_and_secret_payloads_never_returned(ctx, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("secret store must not be opened")

    monkeypatch.setattr(shell_assets, "load_env_secrets", refuse)
    write(
        ctx,
        "bin/env.yaml",
        {
            "env": {
                "API_TOKEN": {
                    "name": "API_TOKEN",
                    "scope": "common",
                    "value": "legacy-secret-canary",
                    "description": "metadata-canary",
                },
                "SAFE": {
                    "name": "SAFE",
                    "scope": "common",
                    "value": "ordinary-value-canary",
                },
                "phone__SAFE": {
                    "name": "SAFE",
                    "scope": "host",
                    "host": "phone",
                    "secret_ref": "reference-canary",
                    "contexts": ["user"],
                },
                "other__IGNORED": {
                    "name": "IGNORED",
                    "scope": "host",
                    "host": "other",
                    "value": "foreign-canary",
                },
            }
        },
    )
    write(
        ctx,
        "bin/aliases.yaml",
        {
            "aliases": {
                "sample": {
                    "name": "sample",
                    "scope": "common",
                    "value": "alias-canary",
                    "tags": ["tag-canary"],
                }
            }
        },
    )
    write(
        ctx,
        "bin/functions.yaml",
        {
            "functions": {
                "sample": {
                    "name": "sample",
                    "scope": "common",
                    "body": "function-canary",
                }
            }
        },
    )
    # Even a dangling secret-store link must not be dereferenced.
    (ctx.dotfiles / "bin/env.secrets.yaml.openssl").symlink_to(ctx.home / "missing")
    result = report(ctx)
    assert result["status"] == "valid", result
    encoded = json.dumps(result)
    assert "canary" not in encoded
    rows = {r["id"]: r for r in result["shell_assets"]["env"]}
    assert rows["API_TOKEN"]["value_kind"] == "legacy_sensitive"
    assert rows["phone__SAFE"]["value_kind"] == "encrypted_reference"
    assert rows["other__IGNORED"]["reason"] == "host_scope"
    assert result["overlapping_declarations"] == [
        {"kind": "env", "name": "SAFE", "declarations": ["SAFE", "phone__SAFE"]}
    ]
    assert result["sources"]["env-secrets"]["status"] == "separate_verification"


def test_plugin_and_tool_group_selection_parity(ctx):
    write(
        ctx,
        "bin/tools.yaml",
        {
            "tools": {
                "yes-tool": {
                    "enabled": True,
                    "contexts": ["user"],
                    "install": {"command": "never-run-canary"},
                },
                "no-tool": {"enabled": False},
            }
        },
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
                    "plugins": [{"plugin": "owner/one", "enabled": True, "order": 1}],
                },
                "disabled": {
                    "order": 2,
                    "enabled": False,
                    "plugins": [{"plugin": "owner/two", "order": 1}],
                },
            },
        },
    )
    result = report(ctx)
    assert result["status"] == "valid", result
    assert {r["id"]: r["selected"] for r in result["tools"]} == {
        "yes-tool": True,
        "no-tool": False,
    }
    assert {r["id"]: r["selected"] for r in result["plugins"]} == {
        "owner/one": True,
        "owner/two": False,
    }
    assert "canary" not in json.dumps(result)
    with runtime_scope(ctx):
        assert {
            r["id"] for r in result["startup_order"] if r["category"] == "plugin"
        } == {r["plugin"] for r in zsh.resolve_plugins("phone", "user")}


def test_configuration_change_during_report_is_refused(ctx, monkeypatch):
    orig = effective.verify_configuration_snapshot

    def change():
        (ctx.dotfiles / "bin/hosts.yaml").write_text("phone: {enabled: false}\n")
        orig()

    monkeypatch.setattr(effective, "verify_configuration_snapshot", change)
    result = report(ctx)
    assert result["status"] == "changed" and "mappings" not in result


def test_new_fragment_during_report_is_refused(ctx, monkeypatch):
    orig = effective.verify_configuration_snapshot

    def change():
        write(ctx, "bin/dotclirc/hosts/phone.yaml", {"files": {}})
        orig()

    monkeypatch.setattr(effective, "verify_configuration_snapshot", change)
    assert report(ctx)["status"] == "changed"


def test_new_canonical_preempts_legacy_during_report(ctx, monkeypatch):
    write(ctx, "bin/dotclirc.json", {"common": {}, "hosts": {}})
    orig = effective.verify_configuration_snapshot

    def change():
        write(ctx, "bin/dotclirc.yaml", {"common": {}, "hosts": {}})
        orig()

    monkeypatch.setattr(effective, "verify_configuration_snapshot", change)
    assert report(ctx)["status"] == "changed"


def test_schema_error_does_not_disclose_source(ctx):
    (ctx.dotfiles / "bin/env.yaml").write_text(
        "env: {canary-secret: {unknown: canary-value}}"
    )
    result = report(ctx)
    assert result["status"] == "invalid" and result["section"] == "env"
    assert "canary" not in json.dumps(result)


def test_host_selection_and_default_runtime(ctx):
    assert report(ctx, host="PHONE")["runtime"]["host"] == "phone"
    assert report(ctx, host="other")["runtime"]["host_enabled"] is False
    assert report(ctx, host="missing")["status"] == "not_found"
    assert report(ctx, host="../../x")["status"] == "invalid"
    assert report(ctx, context="../../x")["status"] == "invalid"
    assert report(ctx, host=None, context=None)["runtime"]["host"] == "phone"


def test_cli_and_authenticated_web_report_parity(ctx, monkeypatch):
    env = {
        **os.environ,
        "HOME": str(ctx.home),
        "DOTCLI_REPO_ROOT": str(ctx.repository),
        "DOTFILES": str(ctx.dotfiles),
        "XDG_STATE_HOME": str(ctx.state.parent),
        "DOTCLI_HOST": "phone",
        "DOTCLI_SHELL_CONTEXT": "user",
    }
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "dotcli",
            "config",
            "effective",
            "--host",
            "phone",
            "--context",
            "user",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    cli = json.loads(result.stdout)
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", "effective-owner-token")
    for key in (
        "DOTCLI_WEB_ALLOW_REMOTE",
        "DOTCLI_WEB_ALLOWED_HOSTS",
        "DOTCLI_WEB_TRUSTED_PROXY_IPS",
    ):
        monkeypatch.delenv(key, raising=False)
    headers = {"Authorization": "Bearer effective-owner-token"}
    with TestClient(
        create_app(runtime_context=ctx),
        base_url="http://localhost",
        client=("127.0.0.1", 50000),
    ) as client:
        url = "/api/config/effective?host=phone&context=user"
        assert client.get(url).status_code == 401
        response = client.get(url, headers=headers)
        assert response.status_code == 200 and response.json() == cli
        assert response.headers["cache-control"] == "no-store"
        assert (
            client.get(
                "/api/config/effective?host=missing", headers=headers
            ).status_code
            == 404
        )
    assert not ctx.state.exists()


def test_snapshot_guard_requires_scope_and_checks_all_observed_files(ctx):
    with pytest.raises(RuntimeError):
        verify_configuration_snapshot()
    first = write(ctx, "bin/first.yaml", {"x": 1})
    second = write(ctx, "bin/second.yaml", {"x": 1})
    with configuration_revision_scope():
        load_yaml(first)
        load_yaml(second)
        first.write_text("x: 2\n")
        with pytest.raises(ConfigurationConflict):
            verify_configuration_snapshot()


def test_remote_detection_is_explicitly_deferred(ctx):
    write(
        ctx,
        "bin/tools.yaml",
        {
            "tools": {
                "unavailable": {
                    "detect": {"command": "nonexistent-dotcli-test-command"}
                }
            }
        },
    )
    result = report(ctx, host="other")
    assert result["status"] == "valid"
    assert result["runtime"]["availability_scope"] == "target_detection_deferred"
    assert result["tools"][0]["selected"] and result["tools"][0]["available"] is None
    result = report(ctx, host="phone")
    assert (
        result["tools"][0]["available"] is False and not result["tools"][0]["selected"]
    )


def test_binaries_and_completions_obey_scope_and_context(ctx):
    write(
        ctx,
        "bin/binaries.yaml",
        {
            "binaries": {
                "common-bin": {"scope": "common", "source_path": "common/bin/tool"},
                "other-bin": {
                    "scope": "host",
                    "host": "other",
                    "source_path": "other/bin/tool",
                },
            }
        },
    )
    write(
        ctx,
        "bin/completions.yaml",
        {
            "completions": {
                "completion": {
                    "scope": "common",
                    "source_path": "common/completions/_tool",
                    "target_name": "tool",
                    "kind": "zsh",
                    "contexts": ["sudo"],
                }
            }
        },
    )
    result = report(ctx)
    assert result["status"] == "valid", result
    assert {r["id"]: r["selected"] for r in result["binaries"]} == {
        "common-bin": True,
        "other-bin": False,
    }
    assert result["completions"][0]["reason"] == "context_scope"
    assert report(ctx, context="sudo")["completions"][0]["selected"]


def test_builtin_tools_source_distinguished_from_missing_config(ctx):
    (ctx.dotfiles / "bin/tools.yaml").unlink()
    result = report(ctx)
    assert result["status"] == "valid"
    assert result["sources"]["tools"] == {"status": "builtin_defaults", "sources": []}
    assert result["tools"] and result["sources"]["binaries"]["status"] == "absent"


def test_legacy_completion_projection_is_read_only(ctx):
    write(
        ctx,
        "bin/binaries.yaml",
        {
            "binaries": {
                "completion__rg": {
                    "asset_kind": "completion_only",
                    "scope": "common",
                    "target_name": "rg",
                    "kind": "completion",
                    "language": "zsh",
                    "completion": {"path": "common/completions/_rg", "kind": "zsh"},
                }
            }
        },
    )
    before = inventory(ctx)
    value = report(ctx)
    assert value["status"] == "valid", value
    assert value["binaries"] == []
    assert value["completions"] == [
        {
            "id": "completion__rg",
            "scope": "common",
            "selected": True,
            "reason": "selected",
            "sources": ["bin/binaries.yaml"],
            "legacy_projection": True,
        }
    ]
    assert inventory(ctx) == before and not ctx.state.exists()


def test_conflicting_legacy_completion_is_not_silently_replaced(ctx):
    write(
        ctx,
        "bin/binaries.yaml",
        {
            "binaries": {
                "completion__rg": {
                    "asset_kind": "completion_only",
                    "scope": "common",
                    "target_name": "rg",
                    "kind": "completion",
                    "language": "zsh",
                    "completion": {"path": "common/completions/_rg", "kind": "zsh"},
                }
            }
        },
    )
    write(
        ctx,
        "bin/completions.yaml",
        {
            "completions": {
                "completion__rg": {
                    "scope": "common",
                    "target_name": "rg",
                    "source_path": "common/completions/_different",
                    "kind": "zsh",
                }
            }
        },
    )
    before = inventory(ctx)
    value = report(ctx)
    assert value["status"] == "invalid" and value["section"] == "assets"
    assert inventory(ctx) == before
