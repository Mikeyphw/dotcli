from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

def text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")

def load_module(rel: str, name: str, *, env: dict[str, str] | None = None, filetype_stub: bool = False):
    old = {}
    if env:
        for k,v in env.items(): old[k] = os.environ.get(k); os.environ[k] = v
    previous_filetype = sys.modules.get("filetype")
    if filetype_stub:
        stub = types.ModuleType("filetype"); stub.guess = lambda _p: None; sys.modules["filetype"] = stub
    try:
        spec = importlib.util.spec_from_file_location(name, ROOT / rel)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        if env:
            for k,v in old.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v
        if filetype_stub:
            if previous_filetype is None: sys.modules.pop("filetype", None)
            else: sys.modules["filetype"] = previous_filetype

def test_audit_coverage_exact():
    coverage = json.loads(text("tests/fixtures/ov37_38_audit_coverage.json"))
    assert len(coverage["OV37"]) == 7 == len(set(coverage["OV37"]))
    assert len(coverage["OV38"]) == 14 == len(set(coverage["OV38"]))

def test_topg_failure_does_not_consume_success_throttle(tmp_path: Path):
    bindir = tmp_path / "bin"; bindir.mkdir()
    stub = bindir / "topgrade"
    stub.write_text('#!/usr/bin/env bash\nexit "${TOPGRADE_RC:-0}"\n', encoding='utf-8'); stub.chmod(0o755)
    script = ROOT / "dotfiles/common/bin/topg"
    home = tmp_path / "home"; home.mkdir()
    state = tmp_path / "state"
    env = os.environ.copy(); env.update(HOME=str(home), XDG_STATE_HOME=str(state), PATH=f"{bindir}:{env['PATH']}", TOPGRADE_RC="9")
    failed = subprocess.run([os.fspath(script), "--quiet"], env=env, text=True, capture_output=True)
    assert failed.returncode == 9
    assert not (state / "dotcli/topgrade-last-success").exists()
    attempt = json.loads((state / "dotcli/topgrade-attempt.json").read_text())
    assert attempt["status"] == "failed" and attempt["returncode"] == 9
    env["TOPGRADE_RC"] = "0"
    retry = subprocess.run([os.fspath(script), "--quiet"], env=env, text=True, capture_output=True)
    assert retry.returncode == 0, retry.stderr
    assert (state / "dotcli/topgrade-last-success").read_text().strip().isdigit()
    assert json.loads((state / "dotcli/topgrade-attempt.json").read_text())["status"] == "success"

def test_retry_state_carry_forward_contracts():
    for rel in ["dotfiles/mike_work/bin/build_sv", "dotfiles/mike_550XDA/bin/build_sv"]:
        s=text(rel); assert "Persist only after successful completion" in s and "Build failed; successful-state marker left unchanged" in s
    hook=text("dotfiles/common/bin/dotsync_hook.sh")
    assert "if dotcli rsync sync --all-hosts; then" in hook and "dotsync-last-success" in hook
    tree="\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in (ROOT/"dotfiles").rglob("*") if p.is_file() and p.stat().st_size < 2_000_000)
    assert "dotsync -X" not in tree

def test_chroot_existing_user_is_idempotent():
    s=text("dotfiles/chroot-setup/setup.py")
    assert 'username_q = shlex.quote(str(config["username"]))' in s
    assert "if id -u {username_q} >/dev/null 2>&1" in s
    assert "usermod -g users" in s
    assert "grep -Fqx -- {sudo_line_q}" in s

def test_autonotification_rejects_protected_override_and_filename_escape(tmp_path: Path):
    mod=load_module("dotfiles/termux/tasker/autonotification_generic_helper.py", "ov38_auto")
    with pytest.raises(ValueError, match="collides"):
        mod.build_autonotification_fields(notification_id="1", title="t", text="x", persistent=True, extra_fields=[("persistent","garbage")])
    with pytest.raises(ValueError):
        mod.build_autonotification_fields(notification_id="1", title="t", text="x", extra_fields=[("foo-bar","1"),("foo bar","2")])
    assert mod.tasker_name_for_field("Foo-Bar") == "an_foo_bar"
    with pytest.raises(ValueError): mod.write_javascriptlet_library(output_dir=tmp_path, filename="../escape.js")
    assert not (tmp_path.parent / "escape.js").exists()

def load_router(tmp_path: Path):
    ext=tmp_path/"external"; home=tmp_path/"home"; ext.mkdir(); home.mkdir()
    return load_module("dotfiles/termux/tasker/wallpaper-functions/wallpaper_router.py", f"router_{tmp_path.name}", env={"EXTERNAL_STORAGE":str(ext),"HOME":str(home)})

def test_router_malformed_config_fails_closed_and_preserves_bytes(tmp_path: Path):
    mod=load_router(tmp_path); mod.CONFIG_JSON.parent.mkdir(parents=True, exist_ok=True)
    original=b'{broken'; mod.CONFIG_JSON.write_bytes(original)
    with pytest.raises(mod.StateError): mod.cmd_set_mode("bing")
    assert mod.CONFIG_JSON.read_bytes() == original

def test_router_history_corruption_blocks_current_transition(tmp_path: Path):
    mod=load_router(tmp_path); mod.TASKER_DIR.mkdir(parents=True,exist_ok=True); mod.TMP_DIR.mkdir(parents=True,exist_ok=True)
    mod.CHOSEN_JSON.write_text(json.dumps({"url":"https://new/x.jpg","title":"new"}))
    old_current=json.dumps({"url":"https://old/x.jpg"}).encode(); mod.CURRENT_JSON.write_bytes(old_current)
    old_history=b'{bad'; mod.HISTORY_JSON.write_bytes(old_history)
    with pytest.raises(mod.StateError): mod._capture_current("reddit")
    assert mod.CURRENT_JSON.read_bytes()==old_current and mod.HISTORY_JSON.read_bytes()==old_history

def test_router_repair_deep_fills_without_promoting_chosen(tmp_path: Path):
    mod=load_router(tmp_path); mod.TASKER_DIR.mkdir(parents=True,exist_ok=True); mod.TMP_DIR.mkdir(parents=True,exist_ok=True)
    cfg={"mode":"reddit","fallback":True,"reddit":{"append":False,"subs":"custom"},"bing":{"enabled":False}}
    mod.CONFIG_JSON.write_text(json.dumps(cfg)); mod.HISTORY_JSON.write_text('[]'); mod.CURRENT_JSON.write_text('{}')
    mod.CHOSEN_JSON.write_text(json.dumps({"url":"https://chosen/not-current.jpg"}))
    mod.cmd_repair()
    out=json.loads(mod.CONFIG_JSON.read_text())
    assert out["reddit"]["subs"]=="custom" and out["reddit"]["append"] is False
    assert "stale_after_hours" in out["reddit"] and out["bing"]["enabled"] is False
    assert json.loads(mod.CURRENT_JSON.read_text()) == {}

def test_exclude_current_uses_current_not_chosen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    mod=load_router(tmp_path); mod.TASKER_DIR.mkdir(parents=True,exist_ok=True); mod.TMP_DIR.mkdir(parents=True,exist_ok=True)
    mod.CURRENT_JSON.write_text(json.dumps({"url":"https://current/x.jpg"})); mod.CHOSEN_JSON.write_text(json.dumps({"url":"https://chosen/x.jpg"}))
    calls=[]; monkeypatch.setattr(mod,"_run",lambda args: calls.append(args) or "")
    mod.cmd_exclude_current(); assert calls[0][-1] == "https://current/x.jpg"

def test_reddit_append_false_is_not_overridden_by_staleness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    mod=load_router(tmp_path); cfg=json.loads(json.dumps(mod.DEFAULT_CONFIG)); cfg["reddit"]["append"]=False
    monkeypatch.setattr(mod,"_load_config",lambda: cfg); calls=[]
    monkeypatch.setattr(mod,"_run",lambda args: calls.append(args) or "")
    monkeypatch.setattr(mod,"_capture_current",lambda _source: None)
    mod.cmd_reddit(); assert "--append" not in calls[0]

def load_wall(tmp_path: Path):
    home=tmp_path/"home"; ext=tmp_path/"external"; home.mkdir(); ext.mkdir()
    return load_module("dotfiles/termux/tasker/wallpaper-functions/wall_v2.py", f"wall_{tmp_path.name}", env={"HOME":str(home),"EXTERNAL_STORAGE":str(ext)}, filetype_stub=True)

def test_wall_v2_malformed_state_fails_closed(tmp_path: Path):
    mod=load_wall(tmp_path); mod.STATE_DIR.mkdir(parents=True,exist_ok=True); original=b'{bad'; mod.DB_JSON.write_bytes(original)
    with pytest.raises(ValueError): mod._load_db()
    assert mod.DB_JSON.read_bytes()==original

def test_partial_reddit_fetch_preserves_db_and_bag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    mod=load_wall(tmp_path); mod.STATE_DIR.mkdir(parents=True,exist_ok=True)
    db=b'[{"url":"https://old/x.jpg","created_utc":1}]'; bag=b'["https://old/x.jpg"]'; mod.DB_JSON.write_bytes(db); mod.BAG_JSON.write_bytes(bag)
    def fetch(sub, **_kw):
        if sub=="bad": raise RuntimeError("offline")
        return [mod.RedditImage("https://new/x.jpg","new",sub,"",2,"single")]
    monkeypatch.setattr(mod,"_fetch_subreddit_images",fetch)
    args=argparse.Namespace(subs="good,bad",listing="hot",t="month",limit=10,flair="",include="",exclude="",append=False)
    with pytest.raises(SystemExit): mod.cmd_fetch(args)
    assert mod.DB_JSON.read_bytes()==db and mod.BAG_JSON.read_bytes()==bag

def test_bing_magic_validation_and_atomic_contract(tmp_path: Path):
    mod=load_module("dotfiles/termux/tasker/wallpaper-functions/bing_wall.py", "ov38_bing", env={"EXTERNAL_STORAGE":str(tmp_path)})
    assert mod._image_kind(b"\xff\xd8\xff"+b"x"*20)=="jpeg"
    assert mod._image_kind(b"<html>nope</html>") is None
    s=text("dotfiles/termux/tasker/wallpaper-functions/bing_wall.py")
    assert "Bing download is not a validated image" in s and "_publish_pair" in s and "os.replace" in s

def test_desktop_wallpaper_downloads_are_staged_and_validated():
    for rel in ["dotfiles/mike_work/bin/set_wallpaper.sh","dotfiles/mike_550XDA/bin/set_wallpaper.sh"]:
        s=text(rel); assert "mktemp" in s and "file -b --mime-type" in s and "curl -fLsS" in s
        assert 'mv -f -- "$tmp" "$FINAL"' in s
