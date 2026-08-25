#!/data/data/com.termux/files/usr/bin/env python3
"""Bing wallpaper helper for Tasker/Termux.

Writes:
- /storage/emulated/0/.tmp/chosen.jpg
- /storage/emulated/0/.tmp/chosen.json
"""

from __future__ import annotations

import json
import os
import tempfile
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

EXTERNAL = os.environ.get("EXTERNAL_STORAGE", "/storage/emulated/0")
TMP_DIR = Path(EXTERNAL) / ".tmp"
CHOSEN_JPG = TMP_DIR / "chosen.jpg"
CHOSEN_JSON = TMP_DIR / "chosen.json"
USER_AGENT = "tasker-wallpaper-bing/1.0"


def _http_json(url: str, timeout: int = 20) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _download(url: str, dest: Path, timeout: int = 35) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=dest.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.write_bytes(data)
    os.replace(tmp, dest)


def _pick_best_url(image: dict[str, Any]) -> str:
    urlbase = str(image.get("urlbase") or "").strip()
    if urlbase:
        return f"https://www.bing.com{urlbase}_UHD.jpg"
    url = str(image.get("url") or "").strip()
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if url:
        return f"https://www.bing.com{url}"
    raise SystemExit("ERR|bing: no image url found")


def main() -> None:
    api = "https://www.bing.com/HPImageArchive.aspx?format=js&idx=0&n=1&mkt=en-US"
    payload = _http_json(api)
    images = payload.get("images") or []
    if not images:
        raise SystemExit("ERR|bing: no images in response")
    image = images[0]
    img_url = _pick_best_url(image)
    copyright_text = str(image.get("copyright") or "").strip()
    copyright_link = str(image.get("copyrightlink") or "").strip()
    title = copyright_text.split(" (", 1)[0].strip() or "Bing Wallpaper"

    _download(img_url, CHOSEN_JPG)

    meta = {
        "source": "bing",
        "title": title,
        "description": copyright_text,
        "url": img_url,
        "post_url": f"https://www.bing.com{copyright_link}" if copyright_link.startswith("/") else copyright_link,
        "kind": "single",
    }
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    CHOSEN_JSON.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(img_url)


if __name__ == "__main__":
    main()
