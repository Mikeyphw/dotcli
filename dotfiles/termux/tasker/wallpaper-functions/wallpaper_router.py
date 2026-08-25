#!/data/data/com.termux/files/usr/bin/env python3
"""Router for merged Wallpapers Tasker project."""

from __future__ import annotations

import json
import os
import tempfile
import subprocess
import sys
import time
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
    "mode": "auto",
    "fallback": True,
    "notify": True,
    "screen_off_refresh": False,
    "target": "both",
    "reddit": {
        "subs": "earthporn,beachporn,ExposurePorn,BotanicalPorn,wildlifephotography,filmphotography,photographs,photos,itookapicture,AutumnPorn",
        "listing": "top",
        "t": "month",
        "limit": 40,
        "flair": "",
        "include": "",
        "exclude": "fanart,fan art",
        "append": True,
        "stale_after_hours": 24,
    },
    "bing": {"enabled": True}
}


def _read_json(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return fallback


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _run(args: list[str]) -> str:
    proc = subprocess.run(args, text=True, capture_output=True)
    if proc.returncode != 0:
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)
        raise SystemExit(proc.returncode)
    return proc.stdout.strip()


def cmd_init() -> None:
    TASKER_DIR.mkdir(parents=True, exist_ok=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_JSON.exists():
        _write_json(CONFIG_JSON, DEFAULT_CONFIG)
    if not CURRENT_JSON.exists():
        _write_json(CURRENT_JSON, {})
    if not HISTORY_JSON.exists():
        _write_json(HISTORY_JSON, [])
    print(f"OK|init|{TASKER_DIR}")


def _load_config() -> dict[str, Any]:
    config = _read_json(CONFIG_JSON, DEFAULT_CONFIG)
    if not isinstance(config, dict):
        config = DEFAULT_CONFIG.copy()
    return config


def _save_config(config: dict[str, Any]) -> None:
    _write_json(CONFIG_JSON, config)


def _reddit_db_stale(config: dict[str, Any]) -> bool:
    db = Path(os.environ.get("HOME", "/data/data/com.termux/files/home")) / ".cache" / "reddit-wallpaper" / "reddit_wallpapers.json"
    if not db.exists():
        return True
    stale_after = int(config.get("reddit", {}).get("stale_after_hours", 24))
    return (time.time() - db.stat().st_mtime) > stale_after * 3600


def _capture_current(source: str) -> None:
    chosen = _read_json(CHOSEN_JSON, {})
    if not isinstance(chosen, dict):
        chosen = {}
    chosen["source"] = source
    chosen["applied_at"] = int(time.time())
    _write_json(CURRENT_JSON, chosen)
    history = _read_json(HISTORY_JSON, [])
    if not isinstance(history, list):
        history = []
    history.insert(0, chosen)
    _write_json(HISTORY_JSON, history[:50])


def cmd_reddit() -> None:
    config = _load_config()
    r = config.get("reddit", {})
    args = [
        sys.executable,
        str(THIS_DIR / "wall_v2.py"),
        "fetch",
        "--subs", str(r.get("subs", DEFAULT_CONFIG["reddit"]["subs"])),
        "--listing", str(r.get("listing", "top")),
        "--t", str(r.get("t", "month")),
        "--limit", str(r.get("limit", 40)),
    ]
    if str(r.get("flair", "")).strip():
        args.extend(["--flair", str(r["flair"])])
    if str(r.get("include", "")).strip():
        args.extend(["--include", str(r["include"])])
    if str(r.get("exclude", "")).strip():
        args.extend(["--exclude", str(r["exclude"])])
    if bool(r.get("append", True)) or _reddit_db_stale(config):
        args.append("--append")

    _run(args)
    _run([sys.executable, str(THIS_DIR / "wall_v2.py"), "pick", "--retries", "4"])
    _capture_current("reddit")
    print("OK|reddit")


def cmd_bing() -> None:
    _run([sys.executable, str(THIS_DIR / "bing_wall.py")])
    _capture_current("bing")
    print("OK|bing")


def cmd_auto() -> None:
    config = _load_config()
    preferred = str(config.get("mode", "auto")).lower()
    fallback = bool(config.get("fallback", True))
    order = ["reddit", "bing"]
    if preferred == "bing":
        order = ["bing", "reddit"]
    elif preferred == "reddit":
        order = ["reddit", "bing"]

    last_err = None
    for mode in order:
        try:
            if mode == "reddit":
                cmd_reddit()
                return
            if mode == "bing" and bool(config.get("bing", {}).get("enabled", True)):
                cmd_bing()
                return
        except SystemExit as e:
            last_err = e
            if not fallback:
                raise
            continue
    raise SystemExit(last_err.code if isinstance(last_err, SystemExit) else 1)


def cmd_exclude_current() -> None:
    chosen = _read_json(CHOSEN_JSON, {})
    url = str(chosen.get("url") or "")
    if not url:
        raise SystemExit("ERR|exclude-current: no chosen url")
    _run([sys.executable, str(THIS_DIR / "wall_v2.py"), "exclude", "--url", url])
    print("OK|excluded")


def cmd_info() -> None:
    chosen = _read_json(CURRENT_JSON, {})
    if not isinstance(chosen, dict) or not chosen:
        print("No current wallpaper metadata.")
        return
    src = chosen.get("source", "?")
    title = chosen.get("title", "")
    extra = chosen.get("subreddit") or chosen.get("description") or ""
    print(f"{src} | {title} | {extra}")


def cmd_stats() -> None:
    out = _run([sys.executable, str(THIS_DIR / "wall_v2.py"), "stats"])
    print(out)


def cmd_set_mode(mode: str) -> None:
    mode = mode.lower().strip()
    if mode not in {"auto", "reddit", "bing"}:
        raise SystemExit("ERR|set-mode: auto|reddit|bing")
    config = _load_config()
    config["mode"] = mode
    _save_config(config)
    print(f"OK|mode|{mode}")


def cmd_repair() -> None:
    cmd_init()
    config = _load_config()
    # normalize missing top-level keys
    for k, v in DEFAULT_CONFIG.items():
        config.setdefault(k, v)
    _save_config(config)
    history = _read_json(HISTORY_JSON, [])
    if not isinstance(history, list):
        history = []
    _write_json(HISTORY_JSON, history[:50])
    if CHOSEN_JSON.exists():
        chosen = _read_json(CHOSEN_JSON, {})
        if isinstance(chosen, dict):
            _write_json(CURRENT_JSON, chosen)
    print("OK|repair")


def main(argv: list[str]) -> None:
    if not argv:
        raise SystemExit("usage: wallpaper_router.py init|reddit|bing|auto|exclude-current|info|stats|set-mode|repair")
    cmd = argv[0]
    if cmd == "init":
        cmd_init()
    elif cmd == "reddit":
        cmd_reddit()
    elif cmd == "bing":
        cmd_bing()
    elif cmd == "auto":
        cmd_auto()
    elif cmd == "exclude-current":
        cmd_exclude_current()
    elif cmd == "info":
        cmd_info()
    elif cmd == "stats":
        cmd_stats()
    elif cmd == "set-mode":
        if len(argv) < 2:
            raise SystemExit("ERR|set-mode: missing mode")
        cmd_set_mode(argv[1])
    elif cmd == "repair":
        cmd_repair()
    else:
        raise SystemExit(f"unknown command: {cmd}")


if __name__ == "__main__":
    main(sys.argv[1:])
