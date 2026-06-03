from pathlib import Path
from unittest.mock import patch

from dotcli.tui.app import detect_tui_runtime


def test_detect_tui_runtime_prefers_installed_dependencies(monkeypatch):
    def fake_find_spec(name: str):
        return object() if name in {"textual", "mikomn_tui", "mikomn_core"} else None

    monkeypatch.delenv("DOTCLI_MIKOMN_SRC", raising=False)
    monkeypatch.delenv("MIKOMN_SRC", raising=False)
    with patch("dotcli.tui.app.find_spec", side_effect=fake_find_spec),          patch("dotcli.tui.app._install_mikomn_source_path") as mock_install:
        bootstrap = detect_tui_runtime()

    assert bootstrap.available is True
    assert bootstrap.framework == "mikomn"
    assert bootstrap.source_path is None
    mock_install.assert_not_called()


def test_detect_tui_runtime_supports_explicit_dev_source_fallback(monkeypatch, tmp_path: Path):
    src_root = tmp_path / "src"
    (src_root / "mikomn_tui").mkdir(parents=True)
    (src_root / "mikomn_core").mkdir(parents=True)

    specs = {
        "textual": object(),
        "mikomn_tui": None,
        "mikomn_core": None,
    }

    def fake_find_spec(name: str):
        return specs.get(name)

    def fake_install() -> str:
        specs["mikomn_tui"] = object()
        specs["mikomn_core"] = object()
        return str(src_root)

    monkeypatch.setenv("DOTCLI_MIKOMN_SRC", str(tmp_path))
    with patch("dotcli.tui.app.find_spec", side_effect=fake_find_spec),          patch("dotcli.tui.app._install_mikomn_source_path", side_effect=fake_install):
        bootstrap = detect_tui_runtime()

    assert bootstrap.available is True
    assert bootstrap.source_path == str(src_root)
    assert "developer source fallback" in bootstrap.message
