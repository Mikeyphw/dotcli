#!/data/data/com.termux/files/usr/bin/env python3
"""Router for merged Wallpapers Tasker project.

State contract:
- chosen.json: candidate produced by a provider, not yet authoritative current state.
- current.json: metadata for the wallpaper that was successfully accepted/applied.
- history.json: prior/current accepted wallpaper metadata only.
- malformed persistent state fails closed except under the explicit ``repair`` command.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

THIS_DIR = Path(__file__).resolve().parent
EXTERNAL = os.environ.get("EXTERNAL_STORAGE", "/storage/emulated/0")
TASKER_DIR = Path(EXTERNAL) / "Tasker" / "Wallpapers"
TMP_DIR = Path(EXTERNAL) / ".tmp"
CONFIG_JSON = TASKER_DIR / "config.json"
CURRENT_JSON = TASKER_DIR / "current.json"
HISTORY_JSON = TASKER_DIR / "history.json"
CHOSEN_JSON = TMP_DIR / "chosen.json"

DEFAULT_CONFIG = {
    "mode": "auto", "fallback": True, "notify": True,
    "screen_off_refresh": False, "target": "both",
    "reddit": {
        "subs": "earthporn,beachporn,ExposurePorn,BotanicalPorn,wildlifephotography,filmphotography,photographs,photos,itookapicture,AutumnPorn",
        "listing": "top", "t": "month", "limit": 40, "flair": "",
        "include": "", "exclude": "fanart,fan art", "append": True,
        "stale_after_hours": 24,
    },
    "bing": {"enabled": True},
}

class StateError(RuntimeError):
    pass

_MISSING = object()

def _read_json(path: Path, *, missing: Any = _MISSING, expected: type | tuple[type, ...] | None = None) -> Any:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        if missing is _MISSING:
            raise StateError(f"missing state: {path}")
        return deepcopy(missing)
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise StateError(f"malformed JSON state {path}: {exc}") from exc
    if expected is not None and not isinstance(value, expected):
        raise StateError(f"invalid state type for {path}: expected {expected}, got {type(value).__name__}")
    return value

def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

def _backup_corrupt(path: Path) -> None:
    if not path.exists():
        return
    stamp = f"{int(time.time())}.{os.getpid()}"
    shutil.copy2(path, path.with_name(f"{path.name}.corrupt.{stamp}"))

def _deep_fill(value: Any, defaults: Any) -> Any:
    if isinstance(defaults, dict):
        if not isinstance(value, dict):
            return deepcopy(defaults)
        out = deepcopy(value)
        for key, default in defaults.items():
            if key not in out:
                out[key] = deepcopy(default)
            elif isinstance(default, dict):
                out[key] = _deep_fill(out[key], default)
        return out
    return value

def _validate_config(config: dict[str, Any]) -> dict[str, Any]:
    if config.get("mode") not in {"auto", "reddit", "bing"}:
        raise StateError("config.mode must be auto|reddit|bing")
    if not isinstance(config.get("fallback"), bool):
        raise StateError("config.fallback must be boolean")
    if not isinstance(config.get("reddit"), dict) or not isinstance(config.get("bing"), dict):
        raise StateError("config reddit/bing sections must be objects")
    if not isinstance(config["reddit"].get("append"), bool):
        raise StateError("config.reddit.append must be boolean")
    if not isinstance(config["bing"].get("enabled"), bool):
        raise StateError("config.bing.enabled must be boolean")
    return config

def cmd_init() -> None:
    TASKER_DIR.mkdir(parents=True, exist_ok=True); TMP_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_JSON.exists(): _write_json(CONFIG_JSON, DEFAULT_CONFIG)
    else: _validate_config(_read_json(CONFIG_JSON, expected=dict))
    if not CURRENT_JSON.exists(): _write_json(CURRENT_JSON, {})
    else: _read_json(CURRENT_JSON, expected=dict)
    if not HISTORY_JSON.exists(): _write_json(HISTORY_JSON, [])
    else: _read_json(HISTORY_JSON, expected=list)
    print(f"OK|init|{TASKER_DIR}")

def _load_config() -> dict[str, Any]:
    if not CONFIG_JSON.exists():
        config = deepcopy(DEFAULT_CONFIG); _write_json(CONFIG_JSON, config); return config
    return _validate_config(_read_json(CONFIG_JSON, expected=dict))

def _save_config(config: dict[str, Any]) -> None:
    _write_json(CONFIG_JSON, _validate_config(config))

def _run(args: list[str]) -> str:
    proc = subprocess.run(args, text=True, capture_output=True)
    if proc.returncode != 0:
        if proc.stderr.strip(): print(proc.stderr.strip(), file=sys.stderr)
        raise SystemExit(proc.returncode)
    return proc.stdout.strip()

def _capture_current(source: str) -> None:
    chosen = _read_json(CHOSEN_JSON, expected=dict)
    if not chosen or not str(chosen.get("url") or "").strip():
        raise StateError("chosen wallpaper metadata is empty/invalid")
    history = _read_json(HISTORY_JSON, missing=[], expected=list)
    current = dict(chosen); current["source"] = source; current["applied_at"] = int(time.time())
    # Validate both objects before either persistent file is mutated.
    new_history = [current] + [x for x in history if isinstance(x, dict)][:49]
    old_current = CURRENT_JSON.read_bytes() if CURRENT_JSON.exists() else None
    old_history = HISTORY_JSON.read_bytes() if HISTORY_JSON.exists() else None
    try:
        _write_json(CURRENT_JSON, current)
        _write_json(HISTORY_JSON, new_history)
    except Exception:
        for path, old in ((CURRENT_JSON, old_current), (HISTORY_JSON, old_history)):
            if old is None:
                path.unlink(missing_ok=True)
            else:
                fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent); os.close(fd)
                tmp = Path(tmp_name); tmp.write_bytes(old); os.replace(tmp, path)
        raise

def cmd_reddit() -> None:
    config = _load_config(); r = config["reddit"]
    args = [sys.executable, str(THIS_DIR / "wall_v2.py"), "fetch", "--subs", str(r.get("subs", DEFAULT_CONFIG["reddit"]["subs"])), "--listing", str(r.get("listing", "top")), "--t", str(r.get("t", "month")), "--limit", str(r.get("limit", 40))]
    for flag, key in (("--flair","flair"),("--include","include"),("--exclude","exclude")):
        if str(r.get(key, "")).strip(): args += [flag, str(r[key])]
    # Explicit append=false is authoritative. Staleness never overrides it.
    if r.get("append") is True: args.append("--append")
    _run(args); _run([sys.executable, str(THIS_DIR / "wall_v2.py"), "pick", "--retries", "4"])
    _capture_current("reddit"); print("OK|reddit")

def cmd_bing() -> None:
    _run([sys.executable, str(THIS_DIR / "bing_wall.py")]); _capture_current("bing"); print("OK|bing")

def cmd_auto() -> None:
    config = _load_config(); preferred = config["mode"]; fallback = config["fallback"]
    order = ["bing","reddit"] if preferred == "bing" else ["reddit","bing"]
    last = None
    for mode in order:
        try:
            if mode == "reddit": cmd_reddit(); return
            if config["bing"].get("enabled") is True: cmd_bing(); return
        except (SystemExit, StateError) as exc:
            last = exc
            if not fallback: raise
    raise SystemExit(getattr(last, "code", 1) or 1)

def cmd_exclude_current() -> None:
    current = _read_json(CURRENT_JSON, expected=dict)
    url = str(current.get("url") or "")
    if not url: raise SystemExit("ERR|exclude-current: no current url")
    _run([sys.executable, str(THIS_DIR / "wall_v2.py"), "exclude", "--url", url]); print("OK|excluded")

def cmd_info() -> None:
    current = _read_json(CURRENT_JSON, missing={}, expected=dict)
    if not current: print("No current wallpaper metadata."); return
    print(f"{current.get('source','?')} | {current.get('title','')} | {current.get('subreddit') or current.get('description') or ''}")

def cmd_stats() -> None: print(_run([sys.executable, str(THIS_DIR / "wall_v2.py"), "stats"]))

def cmd_set_mode(mode: str) -> None:
    mode = mode.lower().strip()
    if mode not in {"auto","reddit","bing"}: raise SystemExit("ERR|set-mode: auto|reddit|bing")
    config = _load_config(); config["mode"] = mode; _save_config(config); print(f"OK|mode|{mode}")

def cmd_repair() -> None:
    TASKER_DIR.mkdir(parents=True, exist_ok=True); TMP_DIR.mkdir(parents=True, exist_ok=True)
    try: config = _read_json(CONFIG_JSON, missing={}, expected=dict)
    except StateError: _backup_corrupt(CONFIG_JSON); config = {}
    config = _validate_config(_deep_fill(config, DEFAULT_CONFIG)); _write_json(CONFIG_JSON, config)
    try: history = _read_json(HISTORY_JSON, missing=[], expected=list)
    except StateError: _backup_corrupt(HISTORY_JSON); history = []
    _write_json(HISTORY_JSON, [x for x in history if isinstance(x, dict)][:50])
    try: current = _read_json(CURRENT_JSON, missing={}, expected=dict)
    except StateError: _backup_corrupt(CURRENT_JSON); current = {}
    _write_json(CURRENT_JSON, current)
    # chosen is intentionally not promoted to current by repair.
    print("OK|repair")

def main(argv: list[str]) -> None:
    if not argv: raise SystemExit("usage: wallpaper_router.py init|reddit|bing|auto|exclude-current|info|stats|set-mode|repair")
    cmd=argv[0]
    try:
        if cmd=="init": cmd_init()
        elif cmd=="reddit": cmd_reddit()
        elif cmd=="bing": cmd_bing()
        elif cmd=="auto": cmd_auto()
        elif cmd=="exclude-current": cmd_exclude_current()
        elif cmd=="info": cmd_info()
        elif cmd=="stats": cmd_stats()
        elif cmd=="set-mode":
            if len(argv)<2: raise SystemExit("ERR|set-mode: missing mode")
            cmd_set_mode(argv[1])
        elif cmd=="repair": cmd_repair()
        else: raise SystemExit(f"unknown command: {cmd}")
    except StateError as exc:
        raise SystemExit(f"ERR|state|{exc}") from exc

if __name__ == "__main__": main(sys.argv[1:])
