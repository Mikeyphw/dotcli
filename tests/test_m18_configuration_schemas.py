"""M18 versioned schemas, strict decoding and non-mutating CLI/Web validation."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dotcli import config_io, paths
from dotcli.capabilities import capability_policy_for, load_capabilities
from dotcli.config_schemas import (
    SCHEMA_KINDS,
    get_schema,
    inspect_configurations,
    schema_catalog,
    validate_document,
)
from dotcli.config_validation import validate_hosts_config
from dotcli.errors import ValidationError
from dotcli.read_only_config import load_dotclirc_read_only
from dotcli.runtime_context import RuntimeContext, runtime_scope
from dotcli.services.dotclirc import load_dotclirc
from dotcli.web.app import create_app


@pytest.fixture
def runtime(tmp_path):
    ctx = RuntimeContext.capture(
        {"HOME": str(tmp_path / "home"), "DOTCLI_REPO_ROOT": str(tmp_path / "repo")}
    )
    (ctx.dotfiles / "bin").mkdir(parents=True)
    ctx.home.mkdir()
    return ctx


def test_catalog_is_versioned_and_binds_real_validators():
    catalog = schema_catalog()
    assert len(catalog["schemas"]) == len(SCHEMA_KINDS) == 13
    assert len({row["schema_id"] for row in catalog["schemas"]}) == 13
    assert get_schema("hosts").validator is validate_hosts_config
    for version in (2, True, "1"):
        with pytest.raises(ValueError, match="Unsupported"):
            schema_catalog(version=version)
    with pytest.raises(ValueError, match="Unknown"):
        validate_document("unknown", {}, Path("fixture"))
    assert not get_schema("env-secrets").inspectable


@pytest.mark.parametrize(
    "suffix,text",
    [
        (".yaml", "host:\n  enabled: true\n  enabled: false\n"),
        (".json", '{"host":{"enabled":true,"enabled":false}}'),
        (".json5", "{host:{enabled:true,enabled:false}}"),
        (".yaml", "host: &loop {files: *loop}\n"),
        (".yaml", "one: &reused {}\ntwo: &reused {}\n"),
        (".yaml", "host: !unknown secret-canary\n"),
        (".yaml", "number: .inf\n"),
        (".json", '{"value": NaN}'),
        (".json5", "{value: Infinity}"),
        (".json", "null"),
    ],
)
def test_strict_document_decoding_refuses_ambiguous_or_non_data_values(
    tmp_path, suffix, text
):
    source = tmp_path / ("input" + suffix)
    source.write_text(text)
    loader = {
        ".yaml": config_io.load_yaml,
        ".json": config_io.load_json,
        ".json5": config_io.load_json5,
    }[suffix]
    with pytest.raises(ValueError) as error:
        loader(source)
    assert "secret-canary" not in str(error.value)
    assert source.read_text() == text


def test_yaml_roundtrip_and_acyclic_aliases_remain_compatible(tmp_path):
    path = tmp_path / "hosts.yaml"
    path.write_text(
        '# comment\nphone: &shared\n  enabled: true\n  home: "/data/home"\nother: *shared\n'
    )
    data = config_io.load_yaml(path)
    validate_document("hosts", data, path)
    config_io.dump_yaml(path, data)
    assert "# comment" in path.read_text()
    assert config_io.load_yaml(path)["other"]["enabled"] is True


def test_document_budget_and_nonregular_inputs(tmp_path, monkeypatch):
    source = tmp_path / "config.yaml"
    source.write_text("data: " + "x" * 80)
    monkeypatch.setattr(config_io, "MAX_CONFIG_BYTES", 64)
    with pytest.raises(ValueError, match="size limit"):
        config_io.load_yaml(source)
    monkeypatch.setattr(config_io, "MAX_CONFIG_DEPTH", 3)
    with pytest.raises(ValueError, match="limit"):
        config_io.parse_yaml("a: {b: {c: {d: 1}}}", source)
    fifo = tmp_path / "pipe.yaml"
    os.mkfifo(fifo)
    with pytest.raises(ValueError, match="not a regular file"):
        config_io.load_yaml(fifo)


def test_domain_validator_checks_non_string_keys_and_nested_host_files(tmp_path):
    path = tmp_path / "hosts.yaml"
    for data in (
        {1: {}},
        {"phone": {"files": {"../secret": ".secret"}}},
        {"phone": {"files": {"source": {"type": []}}}},
    ):
        with pytest.raises(ValueError):
            validate_document("hosts", data, path)


def test_capabilities_fail_closed_on_invalid_version_and_modes(tmp_path):
    path = tmp_path / "capabilities.yaml"
    for invalid in (
        {"schema_version": 2},
        {"schema_version": True},
        {"assets": None},
        {"assets": {"tool": {"commands": {"ssh": True}}}},
        {"assets": {"tool": {"commands_by_mode": {"exec": 42}}}},
        {"policy": {"capability_failure": "ignore"}},
        {"assets": {"tool": {"commmands": ["ssh"]}}},
    ):
        config_io.dump_yaml(path, invalid)
        with pytest.raises(ValueError):
            load_capabilities(path)
        with pytest.raises(ValueError):
            capability_policy_for("tool", {}, inventory=invalid)
    config_io.dump_yaml(
        path,
        {
            "schema_version": 1,
            "assets": {
                "tool": {"commands": "ssh", "commands_by_mode": {"sync": ["rsync"]}}
            },
        },
    )
    policy = capability_policy_for("tool", {}, inventory=load_capabilities(path))
    assert policy.required_commands == ("ssh",)
    assert policy.commands_by_mode == {"sync": ("rsync",)}


def test_legacy_normalization_does_not_drop_unknown_root_or_coerce_keys(runtime):
    with runtime_scope(runtime):
        config = paths.config_file()
        config.write_text("common: {}\nhosts: {}\nunknown: secret-canary\n")
        with pytest.raises(ValidationError, match="Unknown Dotclirc"):
            load_dotclirc(config)
        config.write_text("common: {}\nhosts:\n  42: {}\n")
        with pytest.raises(ValidationError, match="keys must be non-empty strings"):
            load_dotclirc(config)


def test_readonly_legacy_inspection_matches_live_shape_without_migrating(runtime):
    with runtime_scope(runtime):
        legacy = paths.legacy_config_files()[0]
        legacy.write_text(
            json.dumps({"hosts": {"phone": {"bin/tool": ".local/bin/tool"}}})
        )
        normalized = load_dotclirc_read_only(paths.config_file(), [legacy])
        assert normalized["hosts"]["phone"]["files"] == {"bin/tool": ".local/bin/tool"}
        report = inspect_configurations("dotclirc")
        assert report["status"] == "valid"
        assert report["manifests"][0]["source_format"] == "json"
        assert legacy.exists() and not paths.config_file().exists()
        assert not list(legacy.parent.glob("*.bak"))
        assert not runtime.state.exists()
        assert load_dotclirc(paths.config_file(), [legacy]) == normalized
        assert paths.config_file().exists()


def test_report_distinguishes_absent_invalid_and_secret_verification(runtime):
    with runtime_scope(runtime):
        assert inspect_configurations("hosts")["status"] == "not_verified"
        assert (
            inspect_configurations("env-secrets")["manifests"][0]["status"]
            == "separate_verification"
        )
        paths.env_file().write_text(
            "env:\n  secret-canary:\n    unexpected: secret-value-canary\n"
        )
        result = inspect_configurations("env")
        assert result["invalid_count"] == 1
        assert "secret-canary" not in json.dumps(result)
        assert "secret-value-canary" not in json.dumps(result)
        paths.hosts_file().symlink_to(runtime.dotfiles / "missing.yaml")
        assert inspect_configurations("hosts")["invalid_count"] == 1
        assert not runtime.state.exists()


def test_ambiguous_dotclirc_state_is_not_valid(runtime):
    with runtime_scope(runtime):
        path = paths.config_file()
        path.write_text("common: {}\nhosts: {}\n")
        fragments = path.with_suffix("")
        fragments.mkdir()
        (fragments / "common.yaml").write_text("{}")
        assert inspect_configurations("dotclirc")["invalid_count"] == 1
        assert path.exists() and (fragments / "common.yaml").exists()


def test_real_cli_catalog_and_validation_exit_codes(runtime):
    repo = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "DOTCLI_REPO_ROOT": str(runtime.repository),
        "HOME": str(runtime.home),
        "XDG_STATE_HOME": str(runtime.state.parent),
        "DOTFILES": str(runtime.dotfiles),
        "DOTCLI_CONFIG_FILE": runtime.config_filename,
        "PYTHONPATH": str(repo),
    }

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "dotcli", "config", *args],
            env=env,
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )

    result = run("schema", "hosts")
    assert (
        result.returncode == 0
        and json.loads(result.stdout)["schemas"][0]["schema_id"]
        == "dotcli.config.hosts.v1"
    )
    assert run("validate", "hosts").returncode == 3
    (runtime.dotfiles / "bin/hosts.yaml").write_text("phone: {enabled: yesplease}\n")
    result = run("validate", "hosts")
    assert result.returncode == 2 and json.loads(result.stdout)["invalid_count"] == 1
    (runtime.dotfiles / "bin/hosts.yaml").write_text("phone: {enabled: true}\n")
    assert run("validate", "hosts").returncode == 0
    assert run("schema", "hosts", "--schema-version", "2").returncode == 2
    assert not runtime.state.exists()


def test_web_configuration_routes_use_bound_runtime_and_auth(runtime, monkeypatch):
    monkeypatch.setenv("DOTCLI_WEB_AUTH_TOKEN", "schema-owner-token")
    for key in (
        "DOTCLI_WEB_ALLOW_REMOTE",
        "DOTCLI_WEB_ALLOWED_HOSTS",
        "DOTCLI_WEB_TRUSTED_PROXY_IPS",
    ):
        monkeypatch.delenv(key, raising=False)
    headers = {"Authorization": "Bearer schema-owner-token"}
    with TestClient(
        create_app(runtime_context=runtime),
        base_url="http://localhost",
        client=("127.0.0.1", 50000),
    ) as client:
        assert client.get("/api/config/schemas").status_code == 401
        assert client.get("/api/config/validate").status_code == 401
        result = client.get("/api/config/schemas?kind=hosts", headers=headers)
        assert result.status_code == 200 and result.json()["schemas"][0]["version"] == 1
        assert (
            client.get(
                "/api/config/schemas?kind=hosts&version=2", headers=headers
            ).status_code
            == 422
        )
        assert (
            client.get("/api/config/validate?kind=hosts", headers=headers).status_code
            == 404
        )
        (runtime.dotfiles / "bin/hosts.yaml").write_text("phone: {enabled: true}\n")
        result = client.get("/api/config/validate?kind=hosts", headers=headers)
        assert result.status_code == 200 and result.json()["valid_count"] == 1
        (runtime.dotfiles / "bin/hosts.yaml").write_text(
            "phone: {secret-canary: secret-value}\n"
        )
        result = client.get("/api/config/validate?kind=hosts", headers=headers)
        assert (
            result.status_code == 422
            and "secret-canary" not in result.text
            and "secret-value" not in result.text
        )
    assert not runtime.state.exists()


def test_alias_expansion_budget_is_checked_before_construction(tmp_path, monkeypatch):
    monkeypatch.setattr(config_io, "MAX_CONFIG_NODES", 120)
    text = "a: &a [1, 2, 3, 4]\nb: &b [*a, *a, *a, *a]\nc: &c [*b, *b, *b, *b]\nd: [*c, *c, *c, *c]\n"
    with pytest.raises(ValueError, match="node limit"):
        config_io.parse_yaml(text, tmp_path / "alias.yaml")


def test_filter_identifiers_are_checked_across_manifest_schemas(tmp_path):
    for kind, data in (
        ("tools", {"tools": {"demo": {"only_hosts": ["../bad"]}}}),
        (
            "zsh-plugins",
            {
                "mode": "groups",
                "default_group": "misc",
                "groups": {"misc": {"order": 1, "contexts": ["../bad"]}},
            },
        ),
        (
            "completions",
            {
                "completions": {
                    "demo": {
                        "scope": "common",
                        "kind": "zsh",
                        "target_name": "demo",
                        "source_path": "common/completions/_demo",
                        "exclude_contexts": ["../bad"],
                    }
                }
            },
        ),
    ):
        with pytest.raises(ValueError, match="safe (host|context) identifier"):
            validate_document(kind, data, tmp_path / "fixture.yaml")
