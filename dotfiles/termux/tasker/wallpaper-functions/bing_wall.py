#!/data/data/com.termux/files/usr/bin/env python3
"""Bing wallpaper helper with verified, rollback-safe chosen image publication."""
from __future__ import annotations

import json
import os
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

EXTERNAL = os.environ.get("EXTERNAL_STORAGE", "/storage/emulated/0")
TMP_DIR = Path(EXTERNAL) / ".tmp"
CHOSEN_JPG = TMP_DIR / "chosen.jpg"
CHOSEN_JSON = TMP_DIR / "chosen.json"
USER_AGENT = "tasker-wallpaper-bing/2.0"

def _http_json(url: str, timeout: int = 20) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    value = json.loads(data.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Bing API response is not an object")
    return value

def _image_kind(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"): return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"): return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP": return "webp"
    return None

def _stage_download(url: str, timeout: int = 35) -> Path:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "image/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
        content_type = str(resp.headers.get("Content-Type") or "").lower()
    if len(data) < 1024 or _image_kind(data) is None or (content_type and not content_type.startswith("image/")):
        raise ValueError("Bing download is not a validated image")
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".chosen-image.", suffix=".tmp", dir=TMP_DIR); os.close(fd)
    p=Path(name); p.write_bytes(data); return p

def _pick_best_url(image: dict[str, Any]) -> str:
    urlbase = str(image.get("urlbase") or "").strip()
    if urlbase: return f"https://www.bing.com{urlbase}_UHD.jpg"
    url = str(image.get("url") or "").strip()
    if url.startswith(("http://", "https://")): return url
    if url.startswith("/"): return f"https://www.bing.com{url}"
    raise SystemExit("ERR|bing: no valid image url found")

def _publish_pair(image_stage: Path, meta: dict[str, Any]) -> None:
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    fd, meta_name = tempfile.mkstemp(prefix=".chosen-meta.", suffix=".tmp", dir=TMP_DIR); os.close(fd)
    meta_stage=Path(meta_name); meta_stage.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    old_img = CHOSEN_JPG.read_bytes() if CHOSEN_JPG.exists() else None
    old_meta = CHOSEN_JSON.read_bytes() if CHOSEN_JSON.exists() else None
    try:
        os.replace(image_stage, CHOSEN_JPG)
        os.replace(meta_stage, CHOSEN_JSON)
    except Exception:
        if old_img is None: CHOSEN_JPG.unlink(missing_ok=True)
        else:
            fd,n=tempfile.mkstemp(prefix=".chosen-restore.",dir=TMP_DIR); os.close(fd); p=Path(n); p.write_bytes(old_img); os.replace(p,CHOSEN_JPG)
        if old_meta is None: CHOSEN_JSON.unlink(missing_ok=True)
        else:
            fd,n=tempfile.mkstemp(prefix=".chosen-meta-restore.",dir=TMP_DIR); os.close(fd); p=Path(n); p.write_bytes(old_meta); os.replace(p,CHOSEN_JSON)
        raise
    finally:
        image_stage.unlink(missing_ok=True); meta_stage.unlink(missing_ok=True)

def main() -> None:
    payload = _http_json("https://www.bing.com/HPImageArchive.aspx?format=js&idx=0&n=1&mkt=en-US")
    images = payload.get("images")
    if not isinstance(images, list) or not images or not isinstance(images[0], dict):
        raise SystemExit("ERR|bing: no images in response")
    image=images[0]; img_url=_pick_best_url(image)
    copyright_text=str(image.get("copyright") or "").strip(); copyright_link=str(image.get("copyrightlink") or "").strip()
    meta={"source":"bing","title":copyright_text.split(" (",1)[0].strip() or "Bing Wallpaper","description":copyright_text,"url":img_url,"post_url":f"https://www.bing.com{copyright_link}" if copyright_link.startswith("/") else copyright_link,"kind":"single"}
    stage=_stage_download(img_url); _publish_pair(stage,meta); print(img_url)

if __name__ == "__main__": main()
