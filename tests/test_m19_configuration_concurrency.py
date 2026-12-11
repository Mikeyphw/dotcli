"""M19 optimistic revision refusals and native rollback integration."""

import json
import os
import subprocess
import sys

import pytest

from dotcli.asset_transactions import FilesystemTransaction
from dotcli.config_io import dump_json, dump_yaml, load_json, load_yaml, parse_yaml
from dotcli.config_revisions import (
    ConfigurationConflict,
    configuration_revision_scope,
    read_revision,
)


def test_stale_yaml_refuses_competing_write(tmp_path):
    path = tmp_path / "data.yaml"
    path.write_text("name: before\n")
    with configuration_revision_scope():
        data = load_yaml(path)
        path.write_text("name: competing\n")
        data["name"] = "stale"
        with pytest.raises(ConfigurationConflict, match="reload and retry"):
            dump_yaml(path, data)
    assert path.read_text() == "name: competing\n"


def test_missing_revision_refuses_competing_creation(tmp_path):
    path = tmp_path / "data.yaml"
    with configuration_revision_scope():
        assert load_yaml(path) == {}
        path.write_text("winner: true\n")
        with pytest.raises(ConfigurationConflict):
            dump_yaml(path, {"loser": True})
    assert path.read_text() == "winner: true\n"


def test_same_size_replacement_with_preserved_mtime(tmp_path):
    path = tmp_path / "data.json"
    path.write_text('{"x":1}')
    before = path.stat()
    with configuration_revision_scope():
        data = load_json(path)
        replacement = tmp_path / "replacement"
        replacement.write_text('{"x":2}')
        os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns))
        replacement.replace(path)
        with pytest.raises(ConfigurationConflict):
            dump_json(path, data)
    assert json.loads(path.read_text()) == {"x": 2}


def test_explicit_revision_is_path_bound(tmp_path):
    path = tmp_path / "config.yaml"
    other = tmp_path / "other.yaml"
    path.write_text("# preserved\nx: 1\n")
    revision, raw = read_revision(path)
    data = parse_yaml(raw.decode(), path)
    data["x"] = 2
    with pytest.raises(ValueError, match="different path"):
        dump_yaml(other, data, expected_revision=revision)
    assert not other.exists()
    dump_yaml(path, data, expected_revision=revision)
    assert load_yaml(path)["x"] == 2
    assert path.read_text().startswith("# preserved")
    with pytest.raises(ConfigurationConflict):
        dump_yaml(path, data, expected_revision=revision)


def test_nested_scope_and_own_publication_refresh(tmp_path):
    path = tmp_path / "data.yaml"
    dump_yaml(path, {"x": 0})
    with configuration_revision_scope():
        data = load_yaml(path)
        with configuration_revision_scope():
            data["x"] = 1
            dump_yaml(path, data)
        data = load_yaml(path)
        data["x"] = 2
        dump_yaml(path, data)
    assert load_yaml(path)["x"] == 2


def test_own_rollback_refreshes_revision(tmp_path):
    path = tmp_path / "data.yaml"
    dump_yaml(path, {"x": 0})
    with configuration_revision_scope():
        data = load_yaml(path)
        with (
            pytest.raises(RuntimeError, match="injected"),
            FilesystemTransaction([path]),
        ):
            data["x"] = 1
            dump_yaml(path, data)
            raise RuntimeError("injected")
        assert load_yaml(path)["x"] == 0
        dump_yaml(path, {"x": 2})
    assert load_yaml(path)["x"] == 2


def test_real_process_revision_refusal(tmp_path):
    path = tmp_path / "data.yaml"
    path.write_text("x: 0\n")
    child = subprocess.Popen(
        [
            sys.executable,
            "-c",
            """
import sys
from pathlib import Path
from dotcli.config_io import load_yaml, dump_yaml
from dotcli.config_revisions import configuration_revision_scope, ConfigurationConflict
p = Path(sys.argv[1])
with configuration_revision_scope():
    d = load_yaml(p)
    print('READ', flush=True)
    input()
    d['x'] = 3
    try:
        dump_yaml(p,d)
    except ConfigurationConflict:
        raise SystemExit(23)
""",
            str(path),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout.readline().strip() == "READ"
        dump_yaml(path, {"x": 2})
        _, err = child.communicate("\n", timeout=15)
        assert child.returncode == 23, err
        assert load_yaml(path)["x"] == 2
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


def test_repeat_read_cannot_silently_replace_observed_revision(tmp_path):
    path = tmp_path / "data.yaml"
    path.write_text("x: 0\n")
    with configuration_revision_scope():
        assert load_yaml(path)["x"] == 0
        path.write_text("x: 1\n")
        with pytest.raises(ConfigurationConflict):
            load_yaml(path)
    assert load_yaml(path)["x"] == 1


def test_explicit_json_revision_and_deleted_file(tmp_path):
    path = tmp_path / "data.json"
    path.write_text('{"x":1}')
    revision, _ = read_revision(path)
    path.unlink()
    with pytest.raises(ConfigurationConflict):
        dump_json(path, {"x": 2}, expected_revision=revision)
    assert not path.exists()


def test_conflict_after_reservation_preserves_external_write(tmp_path):
    path = tmp_path / "data.yaml"
    dump_yaml(path, {"x": 0})
    with configuration_revision_scope():
        data = load_yaml(path)
        with (
            pytest.raises((ConfigurationConflict, OSError)),
            FilesystemTransaction([path]) as tx,
        ):
            path.write_text("x: 99\n")
            dump_yaml(path, data)
            tx.commit()
    assert path.read_text() == "x: 99\n"


def test_split_inventory_refuses_new_fragment(tmp_path):
    from dotcli.services.dotclirc import load_dotclirc, save_dotclirc

    path = tmp_path / "dotclirc.yaml"
    common = path.with_suffix("") / "common.yaml"
    hosts = path.with_suffix("") / "hosts"
    hosts.mkdir(parents=True)
    common.write_text("{}\n")
    with configuration_revision_scope():
        data = load_dotclirc(path, [])
        competing = hosts / "newhost.yaml"
        competing.write_text("files: {}\n")
        with pytest.raises(ConfigurationConflict):
            save_dotclirc(data, path)
    assert competing.read_text() == "files: {}\n"


def test_own_fragment_creation_and_deletion_refresh_inventory(tmp_path):
    from dotcli.services.dotclirc import load_dotclirc, save_dotclirc

    path = tmp_path / "dotclirc.yaml"
    with configuration_revision_scope():
        data = load_dotclirc(path, [])
        data["hosts"]["phone"] = {"files": {}}
        save_dotclirc(data, path)
        data = load_dotclirc(path, [])
        data["hosts"].pop("phone")
        save_dotclirc(data, path)
        assert load_dotclirc(path, [])["hosts"] == {}


def test_editor_never_writes_live_config_on_conflict(tmp_path):
    from dotcli.config_io import edit_yaml_config
    from dotcli.config_validation import validate_hosts_config

    path = tmp_path / "hosts.yaml"
    path.write_text("phone:\n  enabled: true\n")

    def editor(candidate):
        assert candidate != path
        assert candidate.stat().st_mode & 0o077 == 0
        candidate.write_text("phone:\n  enabled: false\n")
        path.write_text("phone:\n  enabled: true\nother:\n  enabled: true\n")

    with pytest.raises(ConfigurationConflict):
        edit_yaml_config(path, editor, validate_hosts_config)
    assert "other:" in path.read_text()


def test_editor_validation_and_success_preserve_exact_text(tmp_path):
    from dotcli.config_io import edit_yaml_config
    from dotcli.config_validation import validate_hosts_config

    path = tmp_path / "hosts.yaml"
    path.write_text("phone:\n  enabled: true\n")
    before = path.read_bytes()
    with pytest.raises(ValueError):
        edit_yaml_config(
            path,
            lambda p: p.write_text("phone:\n  enabled: invalid\n"),
            validate_hosts_config,
        )
    assert path.read_bytes() == before
    desired = "# exact comment\nphone:\n  enabled: false\n"
    assert edit_yaml_config(
        path, lambda p: p.write_text(desired), validate_hosts_config
    )
    assert path.read_text() == desired


def test_secret_ciphertext_revision_refuses_stale_write(tmp_path):
    from dotcli import secret_store

    path = tmp_path / "store.enc"
    path.write_bytes(b"old")
    path.chmod(0o600)
    with configuration_revision_scope():
        assert secret_store.read_ciphertext(path) == b"old"
        path.write_bytes(b"new")
        with pytest.raises(ConfigurationConflict):
            secret_store.read_ciphertext(path)
    assert path.read_bytes() == b"new"


def test_legacy_migration_does_not_replace_new_canonical_file(tmp_path):
    from dotcli.config_io import migrate_legacy_config

    path = tmp_path / "hosts.yaml"
    legacy = tmp_path / "hosts.json"
    legacy.write_text('{"old":{"enabled":true}}')

    def validator(data, source):
        assert source == legacy
        path.write_text("new:\n  enabled: true\n")

    with pytest.raises(ConfigurationConflict):
        migrate_legacy_config(path, [legacy], validator)
    assert legacy.exists()
    assert "new:" in path.read_text()


@pytest.mark.parametrize("interface", ["cli", "web"])
def test_live_execution_binds_config_revision(tmp_path, monkeypatch, interface):
    from dotcli.execution_coordinator import coordinated_execution

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = tmp_path / "config.yaml"
    path.write_text("x: 0\n")
    with (
        pytest.raises(ConfigurationConflict),
        coordinated_execution(interface, "apply"),
    ):
        data = load_yaml(path)
        path.write_text("x: 1\n")
        dump_yaml(path, data)
    assert path.read_text() == "x: 1\n"


def test_real_cli_editor_conflict_exit_code(tmp_path):
    repo = tmp_path / "repo"
    home = tmp_path / "home"
    home.mkdir()
    path = repo / "dotfiles" / "bin" / "hosts.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("phone:\n  enabled: true\n")
    editor = tmp_path / "edit.py"
    editor.write_text(
        "import sys\nfrom pathlib import Path\np = Path(sys.argv[1])\nassert p != Path("
        + repr(str(path))
        + ")\np.write_text('phone:\\n  enabled: false\\n')\nPath("
        + repr(str(path))
        + ").write_text('new:\\n  enabled: true\\n')\n"
    )
    env = {
        **os.environ,
        "DOTCLI_REPO_ROOT": str(repo),
        "HOME": str(home),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "DOTCLI_FORCE_INTERACTIVE": "1",
        "EDITOR": f"{sys.executable} {editor}",
    }
    env.pop("DOTFILES", None)
    env.pop("DOTCLI_NONINTERACTIVE", None)
    result = subprocess.run(
        [sys.executable, "-m", "dotcli", "host", "edit"],
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 2, result.stdout + result.stderr
    assert "reload and retry" in " ".join((result.stdout + result.stderr).split())
    assert path.read_text() == "new:\n  enabled: true\n"
