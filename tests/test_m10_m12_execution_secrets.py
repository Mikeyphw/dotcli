"""Execution and authenticated-store regressions."""

import json
import os
import subprocess
import sys

import pytest

from dotcli import secret_store, shell_assets
from dotcli.cancellation import OperationCancelled, checkpoint
from dotcli.config_io import dump_yaml
from dotcli.execution_coordinator import coordinated_execution, execution_receipt
from dotcli.web.state import _capture_service_call
from tests.test_shell_assets import _patch_paths


@pytest.fixture
def store(tmp_path, monkeypatch):
    _patch_paths(monkeypatch, tmp_path)
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "first-key")
    return shell_assets.env_secrets_file()


def test_authenticated_roundtrip_and_random_envelopes():
    values = {"token": "sensitive\nvalue", "unicode": "ação"}
    first = secret_store.encrypt(values, "passphrase")
    second = secret_store.encrypt(values, "passphrase")
    assert first != second
    assert secret_store.decrypt(first, "passphrase") == values
    assert b"sensitive" not in first


@pytest.mark.parametrize("location", [len(secret_store.MAGIC), -1, -20])
def test_authenticated_tampering_refused(location):
    raw = bytearray(secret_store.encrypt({"key": "hidden"}, "correct"))
    raw[location] ^= 1
    with pytest.raises(ValueError, match="authenticated secret store"):
        secret_store.decrypt(bytes(raw), "correct")


def test_rotation_preserves_values_and_refuses_old_key(store, monkeypatch):
    shell_assets.save_env_secrets({"token": "hidden"})
    before = store.read_bytes()
    with pytest.raises(ValueError, match="distinct"):
        shell_assets.secret_storage("rotate", new_passphrase=" first-key ")
    assert store.read_bytes() == before
    assert shell_assets.secret_storage("rotate", new_passphrase="second-key")[
        "verified"
    ]
    assert store.read_bytes() != before
    with pytest.raises(ValueError):
        shell_assets.load_env_secrets()
    monkeypatch.setenv(shell_assets.SECRET_KEY_ENV, "second-key")
    assert shell_assets.load_env_secrets() == {"token": "hidden"}
    assert shell_assets.secret_storage("migrate")["changed"] is False
    assert store.stat().st_mode & 0o777 == 0o600


def test_legacy_cbc_migration(store):
    legacy = subprocess.run(
        [
            "openssl",
            "enc",
            "-aes-256-cbc",
            "-pbkdf2",
            "-salt",
            "-pass",
            "env:DOTCLI_SECRET_KEY",
        ],
        input=b"secrets:\n  token: hidden\n",
        capture_output=True,
        check=True,
    ).stdout
    store.write_bytes(legacy)
    assert shell_assets.secret_storage("verify") == {
        "format": "legacy-cbc",
        "verified": False,
        "readable": True,
    }
    assert store.read_bytes() == legacy
    result = shell_assets.secret_storage("migrate")
    assert result["verified"] and result["legacy_authenticity_verified"] is False
    assert shell_assets.load_env_secrets() == {"token": "hidden"}


def test_rotation_failure_preserves_original(store, monkeypatch):
    shell_assets.save_env_secrets({"token": "hidden"})
    before = store.read_bytes()

    def fail(*args, **kwargs):
        raise OSError("injected publication failure")

    monkeypatch.setattr(shell_assets, "publish_file", fail)
    with pytest.raises(OSError):
        shell_assets.secret_storage("rotate", new_passphrase="second-key")
    assert store.read_bytes() == before
    assert shell_assets.load_env_secrets() == {"token": "hidden"}


def test_unsafe_store_refused(store):
    shell_assets.save_env_secrets({"token": "hidden"})
    other = store.with_suffix(".link")
    os.link(store, other)
    with pytest.raises(ValueError, match="Unsafe"):
        shell_assets.load_env_secrets()
    other.unlink()
    store.rename(other)
    store.symlink_to(other)
    with pytest.raises(ValueError, match="Unsafe"):
        shell_assets.load_env_secrets()


def test_containment_converts_multiple_legacy_values(store):
    raw = {
        "env": {
            name: {
                "name": name,
                "scope": "common",
                "enabled": True,
                "value": "private-" + name,
                "tags": ["private-" + name],
            }
            for name in ["API_TOKEN", "DB_PASSWORD"]
        }
    }
    with pytest.raises(ValueError, match="encrypted"):
        shell_assets.save_env_manifest(raw)
    dump_yaml(shell_assets.env_file(), raw)
    assert "private-API_TOKEN" not in json.dumps(
        shell_assets.render_shell_assets("host1", "user", write=False)
    )
    assert shell_assets.secret_storage("contain")["converted"] == 2
    assert "private-" not in shell_assets.env_file().read_text()
    assert shell_assets.load_env_secrets() == {
        "api_token": "private-API_TOKEN",
        "db_password": "private-DB_PASSWORD",
    }
    assert shell_assets.secret_storage("contain")["changed"] is False
    shell_assets.render_shell_assets("host1", "user")
    root = shell_assets.generated_shell_assets_dir()
    for directory in (root, root / "host1", root / "host1" / "user"):
        assert directory.stat().st_mode & 0o777 == 0o700
    assert (root / "host1/user/common-exports.sh").stat().st_mode & 0o777 == 0o600


def test_receipt_and_cross_process_cancel(crash_environment):
    _, env, _ = crash_environment
    with (
        pytest.raises(OperationCancelled),
        coordinated_execution("cli", "apply") as lease,
    ):
        code = (
            "from dotcli.execution_coordinator import request_execution_cancel; "
            f"print(request_execution_cancel({lease.identifier!r}))"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        checkpoint()
    receipt = execution_receipt(lease.identifier)
    assert receipt["result"]["status"] == "cancelled"
    assert receipt["result"]["exit_code"] == 130
    assert receipt["result"]["external_effects_verified"] is False
    assert [e["type"] for e in receipt["events"]] == ["started", "finished"]


def test_web_output_redacted_before_publication(monkeypatch):
    monkeypatch.setenv("DOTCLI_SECRET_KEY", "first\nsecond")

    def run():
        print('token="secret line one\nsecret line two"')
        print("first\nsecond")

    events = []
    ok, output = _capture_service_call(run, emit=events.append)
    assert ok and "[redacted]" in output
    assert not any(
        x in "\n".join(events) + output for x in ("secret line", "first", "second")
    )
    events.clear()
    ok, output = _capture_service_call(
        run, emit=events.append, confidential_output=True
    )
    assert ok and output == "Remote command output withheld."
    assert events == [output]
