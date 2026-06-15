from pathlib import Path

from dotcli import builder
from dotcli.cli import interaction


def test_prune_backups_uses_interaction_helper(tmp_path: Path) -> None:
    backup = tmp_path / "sample.bak"
    backup.write_text("x")
    removed = interaction.prune_backups(tmp_path, quiet=True)
    assert removed == 1
    assert not backup.exists()


def test_builder_legacy_output_helpers_can_be_patched(monkeypatch) -> None:
    messages: list[str] = []
    monkeypatch.setattr(builder, "_legacy_stdout", lambda message: messages.append(str(message)))
    builder._legacy_stdout("hello")
    assert messages == ["hello"]


def test_main_is_a_thin_wrapper() -> None:
    main_text = (Path(__file__).resolve().parents[1] / "dotcli" / "__main__.py").read_text()
    assert "console.print(" not in main_text
    assert "from .builder import" not in main_text
    assert "from .zsh import" not in main_text
    assert "from .shell_assets import" not in main_text


def test_main_routes_through_cli_bindings_module() -> None:
    main_text = (Path(__file__).resolve().parents[1] / "dotcli" / "__main__.py").read_text()
    assert "from dotcli.cli import bindings as _bindings" in main_text


def test_tui_package_removed() -> None:
    assert not (Path(__file__).resolve().parents[1] / 'dotcli' / 'tui').exists()


def test_no_tui_references_remain_in_python_sources() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    this_file = Path(__file__).resolve()
    patterns = ("dotcli.tui", "interactive_menu", "_interactive_opt_in", "run_tui", "mikomn_tui")
    hits: list[tuple[Path, str]] = []
    for root in (repo_root / "dotcli", repo_root / "tests"):
        for path in root.rglob("*.py"):
            if path == this_file:
                continue
            text = path.read_text(encoding="utf-8")
            for pattern in patterns:
                if pattern in text:
                    hits.append((path, pattern))
    assert hits == []


def test_phase_gate_script_supports_phase5() -> None:
    gate_text = (Path(__file__).resolve().parents[1] / "scripts" / "check_phase_gates.py").read_text()
    assert '"phase5"' in gate_text
    assert 'choices=["phase1", "phase2", "phase3", "phase4", "phase5", "all"]' in gate_text


def test_cli_bindings_route_interactive_helpers_through_first_class_module() -> None:
    bindings_text = (Path(__file__).resolve().parents[1] / "dotcli" / "cli" / "bindings.py").read_text()
    assert "from dotcli.cli.interaction import" in bindings_text
    assert "from dotcli.cli import compat as _compat" not in bindings_text
    assert "from dotcli.cli.legacy_ui import" not in bindings_text
