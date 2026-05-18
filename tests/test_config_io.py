"""
Tests for dotcli.config_io module.
"""

from pathlib import Path

from dotcli.config_io import dump_yaml, load_yaml, load_yaml_with_legacy_migration


def test_load_yaml_preserves_round_trip_mapping(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("# comment\nkey: value\n")
    data = load_yaml(path)
    assert type(data).__name__ == "CommentedMap"
    assert data["key"] == "value"


def test_auto_migrates_legacy_json_to_yaml(tmp_path):
    yaml_path = tmp_path / "hosts.yaml"
    json_path = tmp_path / "hosts.json"
    json_path.write_text('{"host1":{"enabled":true}}')

    data = load_yaml_with_legacy_migration(yaml_path, [json_path])

    assert data["host1"]["enabled"] is True
    assert yaml_path.exists()
    assert not json_path.exists()
    backups = list(tmp_path.glob("hosts.json.migrated*.bak"))
    assert backups


def test_dump_yaml_round_trip(tmp_path):
    path = tmp_path / "config.yaml"
    dump_yaml(path, {"key": "value"})
    loaded = load_yaml(path)
    assert loaded["key"] == "value"


import pytest

from dotcli.config_validation import (
    validate_binaries_config,
    validate_completions_config,
    validate_dotclirc_config,
    validate_dotignore_config,
    validate_hosts_config,
    validate_tools_config,
)


def test_validate_hosts_config_rejects_non_boolean_enabled(tmp_path):
    path = tmp_path / "hosts.yaml"
    path.write_text("host1:\n  enabled: maybe\n")
    data = load_yaml(path)
    with pytest.raises(ValueError, match="enabled"):
        validate_hosts_config(data, path)


def test_validate_dotignore_config_rejects_non_string_patterns(tmp_path):
    path = tmp_path / ".dotignore.yaml"
    path.write_text("common:\n  mapping:\n    - ok\n    - 42\n")
    data = load_yaml(path)
    with pytest.raises(ValueError, match="mapping"):
        validate_dotignore_config(data, path)


def test_validate_dotclirc_config_rejects_invalid_entry_type(tmp_path):
    path = tmp_path / "dotclirc.yaml"
    path.write_text("common:\n  file.txt:\n    target: .file.txt\n    type: weird\n")
    data = load_yaml(path)
    with pytest.raises(ValueError, match="type"):
        validate_dotclirc_config(data, path)


def test_validate_dotclirc_config_accepts_host_files_mapping(tmp_path):
    path = tmp_path / "dotclirc.yaml"
    path.write_text(
        "common: {}\n"
        "hosts:\n"
        "  host1:\n"
        "    ssh_host: host.example\n"
        "    files:\n"
        "      bin/tool:\n"
        "        target: .local/bin/tool\n"
        "        type: file\n"
        "        executable: true\n"
    )
    data = load_yaml(path)
    validated = validate_dotclirc_config(data, path)
    assert validated["hosts"]["host1"]["files"]["bin/tool"]["target"] == ".local/bin/tool"


def test_validate_dotclirc_config_rejects_unknown_top_level_key(tmp_path):
    path = tmp_path / "dotclirc.yaml"
    path.write_text("common: {}\nextra: {}\n")
    data = load_yaml(path)
    with pytest.raises(ValueError, match="unknown keys: extra"):
        validate_dotclirc_config(data, path)


def test_validate_dotclirc_config_rejects_unknown_file_key(tmp_path):
    path = tmp_path / "dotclirc.yaml"
    path.write_text(
        "common:\n"
        "  file.txt:\n"
        "    target: .file.txt\n"
        "    mode: 755\n"
    )
    data = load_yaml(path)
    with pytest.raises(ValueError, match="unknown keys: mode"):
        validate_dotclirc_config(data, path)


def test_validate_dotignore_config_rejects_unknown_top_level_key(tmp_path):
    path = tmp_path / ".dotignore.yaml"
    path.write_text("common: {}\nextra: {}\n")
    data = load_yaml(path)
    with pytest.raises(ValueError, match="unknown keys: extra"):
        validate_dotignore_config(data, path)


def test_validate_binaries_config_accepts_completion_metadata(tmp_path):
    path = tmp_path / "binaries.yaml"
    path.write_text(
        "binaries:\n"
        "  hello:\n"
        "    enabled: true\n"
        "    scope: common\n"
        "    source_path: common/bin/hello\n"
        "    target_name: hello\n"
        "    description: test\n"
        "    kind: script\n"
        "    interpreter: python3\n"
        "    completion:\n"
        "      enabled: true\n"
        "      path: common/completions/_hello\n"
        "      kind: zsh\n"
        "      generated_by: ''\n"
        "    tags:\n"
        "      - python\n"
    )
    data = load_yaml(path)
    validated = validate_binaries_config(data, path)
    assert validated["binaries"]["hello"]["completion"]["path"] == "common/completions/_hello"


def test_validate_binaries_config_accepts_completion_only_entry(tmp_path):
    path = tmp_path / "binaries.yaml"
    path.write_text(
        "binaries:\n"
        "  completion__rg:\n"
        "    asset_kind: completion_only\n"
        "    enabled: true\n"
        "    scope: common\n"
        "    target_name: rg\n"
        "    description: zsh completion for rg\n"
        "    kind: completion\n"
        "    language: zsh\n"
        "    aliases:\n"
        "      - ripgrep\n"
        "    completion:\n"
        "      enabled: true\n"
        "      path: common/completions/_rg\n"
        "      kind: zsh\n"
        "    tags:\n"
        "      - common\n"
        "      - zsh\n"
    )
    data = load_yaml(path)
    validated = validate_binaries_config(data, path)
    assert validated["binaries"]["completion__rg"]["asset_kind"] == "completion_only"


def test_validate_binaries_config_rejects_completion_only_without_completion(tmp_path):
    path = tmp_path / "binaries.yaml"
    path.write_text(
        "binaries:\n"
        "  completion__broken:\n"
        "    asset_kind: completion_only\n"
        "    enabled: true\n"
        "    scope: common\n"
        "    target_name: broken\n"
        "    description: missing completion metadata\n"
        "    kind: completion\n"
    )
    data = load_yaml(path)
    with pytest.raises(ValueError, match="required for completion_only entries"):
        validate_binaries_config(data, path)


def test_validate_completions_config_accepts_managed_completion(tmp_path):
    path = tmp_path / "completions.yaml"
    path.write_text(
        "completions:\n"
        "  hello_completion:\n"
        "    enabled: true\n"
        "    scope: common\n"
        "    target_name: hello\n"
        "    source_path: common/completions/_hello\n"
        "    kind: zsh\n"
        "    description: hello completion\n"
        "    tags:\n"
        "      - common\n"
        "    aliases:\n"
        "      - hi\n"
        "    binary: hello\n"
    )
    data = load_yaml(path)
    validated = validate_completions_config(data, path)
    assert validated["completions"]["hello_completion"]["target_name"] == "hello"


def test_validate_tools_config_rejects_null_key(tmp_path):
    path = tmp_path / "tools.yaml"
    path.write_text(
        "tools:\n"
        "  null:\n"
        "    enabled: true\n"
        "    phase: completion\n"
        "    order: 50\n"
        "    detect:\n"
        "      command: direnv\n"
        "    install:\n"
        "      command: ''\n"
        "    uninstall:\n"
        "      command: ''\n"
        "    update:\n"
        "      command: ''\n"
        "    init:\n"
        "      mode: eval\n"
        "      command: direnv\n"
        "      args: []\n"
        "      use_smartcache: true\n"
    )
    data = load_yaml(path)
    with pytest.raises(ValueError, match="keys must be non-empty strings"):
        validate_tools_config(data, path)
