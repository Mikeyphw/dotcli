from __future__ import annotations

import ast
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOTFILES = ROOT / "dotfiles"

OV29_RAW = set("SBH-068 SBH-133 SBH-182 SBH-203 SBH-207 SBH-235 SBH-246 SBH-247 SBH-255 SBH-265 SBH-268 SBH-269".split())
OV30_RAW = set("SBH-040 SBH-050 SBH-121 SBH-124 SBH-125 SBH-130 SBH-132 SBH-196 SBH-202 SBH-220 SBH-253 SBH-259 SBH-260 SBH-270 SBH-274 SBH-283 SBH-300".split())


def load_script(rel: str, name: str):
    path = DOTFILES / rel
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    loader.exec_module(module)
    return module


def load_function(rel: str, function_name: str, namespace: dict | None = None):
    path = DOTFILES / rel
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    function = next(
        node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == function_name
    )
    module = ast.Module(body=[function], type_ignores=[])
    ns = dict(namespace or {})
    exec(compile(module, str(path), "exec"), ns)
    return ns[function_name]


def test_raw_finding_coverage_is_complete():
    data = json.loads((ROOT / "tests/ov29_30_coverage.json").read_text(encoding="utf-8"))
    assert set(data["OV29"]) == OV29_RAW
    assert set(data["OV30"]) == OV30_RAW


def test_zrun_explicit_config_has_highest_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    default = tmp_path / "xdg" / "zrun" / "config.yaml"
    explicit = tmp_path / "explicit.yaml"
    default.parent.mkdir(parents=True)
    default.write_text("wrappers:\n  d:\n    mode: du_sh\n    command: default-du\n", encoding="utf-8")
    explicit.write_text("wrappers:\n  d:\n    mode: du_sh\n    command: explicit-du\n", encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("ZRUN_CONFIG", str(explicit))
    mod = load_script("common/bin/zrun", "ov29_zrun")
    assert mod.get_wrappers()["d"].command == "explicit-du"


def test_extract_page_urls_corrupt_existing_state_is_preserved(tmp_path: Path):
    inp = tmp_path / "current.json"
    out = tmp_path / "url_info.json"
    inp.write_text(json.dumps({"data": {"children": []}}), encoding="utf-8")
    original = b'{"broken":'
    out.write_bytes(original)
    result = subprocess.run(
        [sys.executable, str(DOTFILES / "termux/bin/extractPageUrls.py"), ".*", "true", "--input", str(inp), "--output", str(out)],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 1
    assert out.read_bytes() == original


def test_extract_page_urls_preserves_unicode_titles(tmp_path: Path):
    inp = tmp_path / "current.json"
    out = tmp_path / "url_info.json"
    title = "Café — 日本語 🫪"
    inp.write_text(
        json.dumps(
            {
                "data": {
                    "children": [
                        {"data": {"link_flair_text": "ok", "url_overridden_by_dest": "https://i.redd.it/a.png", "title": title}}
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, str(DOTFILES / "termux/bin/extractPageUrls.py"), "ok", "false", "--input", str(inp), "--output", str(out)],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(out.read_text(encoding="utf-8"))["https://i.redd.it/a.png"] == title


def test_awesome_plugin_state_rejects_malformed_and_duplicate_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DOTCLI", str(ROOT))
    mod = load_script("common/bin/awesome-zsh-server", "ov29_awesome")
    path = tmp_path / "plugins.yaml"
    mod.PLUGINS_FILE = path
    path.write_text("groups: [broken\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed plugin YAML"):
        mod.read_plugins()
    path.write_text(
        "groups:\n  one:\n    plugins:\n      - plugin: owner/repo\n  two:\n    plugins:\n      - plugin: OWNER/repo\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate plugin identity"):
        mod.read_plugins()


def test_scrcpyw_corrupt_config_fails_closed_and_ipv6_alias_is_network_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    mod = load_script("mike_work/bin/scrcpyw", "ov29_scrcpyw")
    store = mod.ConfigStore()
    store.ensure_dirs()
    original = b'{"aliases":'
    store.config_path.write_bytes(original)
    with pytest.raises(RuntimeError, match="invalid config"):
        store.load_config()
    assert store.config_path.read_bytes() == original
    assert mod.looks_like_ip_target("2001:db8::1")
    assert mod.looks_like_ip_target("[2001:db8::1]:5555")
    assert not mod.looks_like_ip_target("emulator-5554")


def test_scrcpyw_config_schema_and_push_template_are_validated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config2"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data2"))
    mod = load_script("mike_work/bin/scrcpyw", "ov29_scrcpyw_schema")
    cfg = mod.ConfigStore.default_config_static()
    cfg["aliases"] = []
    with pytest.raises(ValueError, match="aliases"):
        mod.validate_config(cfg)
    with pytest.raises(ValueError, match="push_text"):
        mod.validate_push_template("bad {unknown}")
    with pytest.raises(ValueError, match="push_text"):
        mod.validate_push_template("bad {target")


def test_modswitch_schema_validation_and_refresh_contract():
    validate = load_function("mike_work/bin/modSwitch.py", "validate_mods", {"Path": Path})
    assert validate([{"mod": "A", "folders": ["one", "two"]}])[0]["mod"] == "A"
    with pytest.raises(ValueError):
        validate({"mod": "A"})
    with pytest.raises(ValueError, match="duplicate mod identity"):
        validate([{"mod": "A", "folders": []}, {"mod": "a", "folders": []}])
    text = (DOTFILES / "mike_work/bin/modSwitch.py").read_text(encoding="utf-8")
    assert "Re-enumerate before presenting" in text


def test_rust_missing_result_uses_key_presence_as_cache_signal():
    text = (DOTFILES / "common/sourcing/rust-utils.zsh").read_text(encoding="utf-8")
    assert '${+COREUTILS_BIN_CACHE[$tool]}' in text
    assert '[[ -n "${COREUTILS_BIN_CACHE[$tool]}" ]]' not in text


def test_build_sv_hash_excludes_build_outputs_and_success_marker_follows_build():
    text = (DOTFILES / "mike_work/bin/build_sv").read_text(encoding="utf-8")
    assert "-name bin" in text and "-name obj" in text
    build_pos = text.index('if (cd "$folder" && dotnet build -c Dev); then')
    state_pos = text.index('update_state "$folder" "$current_hash"')
    assert build_pos < state_pos
    assert "Build failed; successful-state marker left unchanged" in text


def _zip_manifest(path: Path, version: str, *, duplicate: bool = False) -> None:
    info = zipfile.ZipInfo("manifest.json", date_time=(2020, 1, 1, 0, 0, 0))
    payload = json.dumps({"Name": "Example", "Version": version, "UniqueID": "example.mod"}, sort_keys=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr(info, payload)
        if duplicate:
            info2 = zipfile.ZipInfo("nested/manifest.json", date_time=(2020, 1, 1, 0, 0, 0))
            zf.writestr(info2, payload)


def test_sv_watcher_prerelease_order_duplicate_manifest_and_strong_cache(tmp_path: Path):
    mod = load_script("mike_work/bin/sv_watcher.py", "ov29_sv")
    assert mod.compare_versions("1.0-beta", "1.0") < 0
    assert mod.compare_versions("1.0", "1.0-beta") > 0

    ambiguous = tmp_path / "ambiguous.zip"
    _zip_manifest(ambiguous, "1.0", duplicate=True)
    with pytest.raises(ValueError, match="multiple manifest.json"):
        mod.read_manifest_text_from_zip(ambiguous)

    svdir = tmp_path / "sv"
    svdir.mkdir()
    archive = svdir / "example.zip"
    _zip_manifest(archive, "1.0")
    cache = mod.refresh_sv_cache(svdir, {})
    key = str(archive.resolve())
    first = cache[key]
    stat = archive.stat()
    size = stat.st_size
    _zip_manifest(archive, "2.0")
    assert archive.stat().st_size == size
    os.utime(archive, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    refreshed = mod.refresh_sv_cache(svdir, cache)
    assert refreshed[key].manifest.version == "2.0"
    assert refreshed[key].sha256 != first.sha256


def test_compare_and_move_refreshes_inventory_after_mutations():
    text = (DOTFILES / "mike_work/bin/compare_and_move_mp4").read_text(encoding="utf-8")
    source_loop = text.index("while IFS= read -r -d '' src_file")
    inventory = text.index("mapfile -d '' -t all_target_files", source_loop)
    assert source_loop < inventory
    assert "pre-mutation matches array" in text


def test_merge_pages_urls_is_deterministic():
    text = (DOTFILES / "termux/bin/MergePagesUrls.py").read_text(encoding="utf-8")
    assert 'for path in sorted(directory.glob("url_info*.json"))' in text


def test_analyze_videos_uses_exact_concat_identity_and_skips_derived_inputs(tmp_path: Path):
    mod = load_script("common/bin/analyze_videos.sh", "ov30_analyze")
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir(); output_dir.mkdir()
    (input_dir / "keep.mp4").write_bytes(b"x")
    keep = output_dir / "keep_concat.mp4"
    orphan = output_dir / "gone_concat.mp4"
    keep.write_bytes(b"x"); orphan.write_bytes(b"x")
    mod.delete_orphaned(str(output_dir), str(input_dir), False)
    assert keep.exists()
    assert not orphan.exists()
    text = (DOTFILES / "common/bin/analyze_videos.sh").read_text(encoding="utf-8")
    assert 'file.lower().endswith("_concat.mp4")' in text
    assert "finally:" in text and "shutil.rmtree(work_dir" in text


def test_civilization_identity_is_canonical():
    for host in ("mike_work", "mike_550XDA"):
        text = (DOTFILES / host / "bin/aoe3_civ.py").read_text(encoding="utf-8")
        assert "Japaneses" not in text
        assert '"Japanese"' in text


def test_cpcode_stdout_preserves_rich_markup_literals(tmp_path: Path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "x.txt").write_text("[bold]literal[/bold]\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(DOTFILES / "common/bin/cpcode"), "--folder", str(source), "--extensions", "txt"],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    assert "[bold]literal[/bold]" in result.stdout
    text = (DOTFILES / "common/bin/cpcode").read_text(encoding="utf-8")
    assert "termux-clipboard-set" in text and "wl-copy" in text and "xclip" in text


def test_tv_detection_accepts_uppercase_and_space_or_dot_separators(tmp_path: Path):
    script = DOTFILES / "termux/bin/getDownloadMoveFolder.sh"
    env = {**os.environ, "MOVE_DESTINATIONS_LOG": str(tmp_path / "move.log")}
    for name in ("My Show S01E02.mp4", "My.Show.s01e02.mp4"):
        result = subprocess.run(["bash", str(script), name], text=True, capture_output=True, env=env)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "Download/My Show"


def test_json_manager_numeric_dict_key_duplicate_capacity_and_invalid_max():
    mod = load_script("termux/bin/jsonManager.py", "ov30_json_manager")
    data = {"123": ["old", "keep"]}
    mgr = mod.JsonManager(data, max_values=2)
    mgr.add_value("123", "keep")
    assert data["123"] == ["old", "keep"]
    mgr.add_value("123", "new")
    assert data["123"] == ["keep", "new"]
    with pytest.raises(ValueError, match="positive"):
        mod.JsonManager({}, max_values=0)
    with pytest.raises(KeyError):
        mod.JsonManager({}).remove_value("missing", "x")


def test_json_manager_cli_parser_has_no_duplicate_option_conflict():
    result = subprocess.run(
        [sys.executable, str(DOTFILES / "termux/bin/jsonManager.py"), "--help"],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    assert (DOTFILES / "termux/bin/jsonManager.py").read_text(encoding="utf-8").count("--contains-output") == 1


def test_cedt_edit_preserves_execution_mode_by_not_chmodding():
    tree = ast.parse((DOTFILES / "common/bin/cedt").read_text(encoding="utf-8"))
    fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "edit_file")
    source = ast.unparse(fn)
    assert "chmod" not in source


def test_sort_downloads_extension_and_part_counterpart_semantics(tmp_path: Path):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    video = downloads / "Movie.MP4"
    video.write_bytes(b"video")
    (downloads / "Movie.MP4.part").write_bytes(b"partial")
    env = {**os.environ, "DOWNLOADS_DIR": str(downloads)}
    result = subprocess.run(["bash", str(DOTFILES / "mike_work/bin/sortDownloads.sh")], text=True, capture_output=True, env=env)
    assert result.returncode == 0, result.stderr
    assert video.exists()
    assert not (downloads / "Videos" / video.name).exists()


def test_yazi_filename_overrides_are_lowercase():
    for host in ("mike_work", "mike_550XDA"):
        text = (DOTFILES / host / "yazi/init.lua").read_text(encoding="utf-8")
        assert 'dockerfile = "text/x-dockerfile"' in text
        assert 'readme = "text/markdown"' in text
        assert 'license = "text/plain"' in text
        assert 'Dockerfile =' not in text and 'README =' not in text and 'LICENSE =' not in text


def test_missing_year_uses_file_metadata_not_hardcoded_2023():
    text = (DOTFILES / "mike_work/bin/rename_videos_with_date").read_text(encoding="utf-8")
    assert '${2:-2023}' not in text
    assert 'date -r "$file" +%Y' in text
    assert "<file mtime>" in text


def test_sanitize_videos_handles_uppercase_mp4(tmp_path: Path):
    video = tmp_path / "Sample.MP4"
    video.write_bytes(b"x")
    result = subprocess.run(
        [sys.executable, str(DOTFILES / "mike_work/bin/sanitize_videos.sh"), str(tmp_path), "--dry-run"],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    assert "Sample.MP4" in result.stdout
    assert "Sample.mp4" in result.stdout


def test_sv_watcher_replacement_rolls_back_before_cache_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    mod = load_script("mike_work/bin/sv_watcher.py", "ov29_sv_atomic")
    svdir = tmp_path / "sv"
    downloads = tmp_path / "downloads"
    svdir.mkdir(); downloads.mkdir()
    existing = svdir / "existing.zip"
    incoming = downloads / "incoming.zip"
    _zip_manifest(existing, "1.0")
    _zip_manifest(incoming, "2.0")
    cache = mod.refresh_sv_cache(svdir, {})
    before_keys = set(cache)

    def fail_save(_sv_dir, _cache):
        raise OSError("injected cache publication failure")

    monkeypatch.setattr(mod, "save_cache", fail_save)
    with pytest.raises(OSError, match="injected cache publication failure"):
        mod.move_or_replace_archive(incoming, svdir, cache)

    assert existing.exists()
    assert incoming.exists()
    assert set(cache) == before_keys
    assert not list(svdir.glob(".*.replaced.*.bak"))
    assert [p.name for p in svdir.glob("*.zip")] == ["existing.zip"]
