#!/data/data/com.termux/files/usr/bin/env python3
"""Unified wallpaper backend for Tasker/Termux.

Primary source support:
- Reddit

Recommended Tasker contract:
- Write selected image to:  /storage/emulated/0/.tmp/chosen.jpg
- Write selected metadata to /storage/emulated/0/.tmp/chosen.json

Commands:
  fetch --subs <csv> [--listing hot|top] [--t day|week|month|year|all]
        [--limit 1..100] [--flair <text>] [--include <csv>] [--exclude <csv>] [--append]
  pick [--retries N]
  exclude --url <url>
  reset-bag
  stats
  prune [--max-age-days N]

Design:
- reddit_wallpapers.json stores the current deduped Reddit DB
- reddit_wallpapers_bag.json stores the shuffled no-repeat bag
- excluded.txt stores permanent exclusions as percent-encoded URLs
"""

from __future__ import annotations

import argparse
import html as _html
import json
import os
import tempfile
import random
import filetype
import re
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

TERMUX_HOME = Path(os.environ.get("HOME", "/data/data/com.termux/files/home"))
STATE_DIR = TERMUX_HOME / ".cache" / "reddit-wallpaper"
DB_JSON = STATE_DIR / "reddit_wallpapers.json"
BAG_JSON = STATE_DIR / "reddit_wallpapers_bag.json"
EXCLUDED_TXT = STATE_DIR / "excluded.txt"
EXTERNAL = os.environ.get("EXTERNAL_STORAGE", "/storage/emulated/0")
TMP_DIR = Path(EXTERNAL) / ".tmp"
CHOSEN_JPG = TMP_DIR / "chosen.jpg"
CHOSEN_JSON = TMP_DIR / "chosen.json"

USER_AGENT = "termux-tasker-wallpaper/2.0 (reddit+tasker)"
VALID_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")


@dataclass(frozen=True)
class RedditImage:
    url: str
    title: str
    subreddit: str
    post_url: str
    created_utc: int
    kind: str


def _die(msg: str, code: int = 1) -> None:
    print(f"ERR|{msg}", file=sys.stderr)
    raise SystemExit(code)


def _read_text(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="ignore")
    except FileNotFoundError:
        return ""


def _write_text_atomic(p: Path, content: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".tmp", dir=p.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def _read_json_list(p: Path) -> list[Any]:
    try:
        raw = p.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return []
    if not raw:
        raise ValueError(f"empty persistent JSON state: {p}")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed persistent JSON state {p}: {exc}") from exc
    if not isinstance(data, list):
        raise ValueError(f"persistent JSON state must be a list: {p}")
    return data


def _write_json_atomic(p: Path, obj: Any) -> None:
    _write_text_atomic(p, json.dumps(obj, ensure_ascii=False, indent=2))


def _read_excluded_urls() -> set[str]:
    raw = _read_text(EXCLUDED_TXT).strip()
    if not raw:
        return set()
    out: set[str] = set()
    for enc in [x for x in raw.split(",") if x]:
        try:
            out.add(urllib.parse.unquote(enc))
        except Exception:
            out.add(enc)
    return out


def _write_excluded_urls(urls: set[str]) -> None:
    encoded = ",".join(sorted(urllib.parse.quote(u, safe="") for u in urls if u))
    _write_text_atomic(EXCLUDED_TXT, encoded)


def _norm_csv_arg(val: Optional[str]) -> list[str]:
    if not val:
        return []
    items: list[str] = []
    for chunk in re.split(r"[\r\n,]+", val):
        c = chunk.strip()
        if c:
            items.append(c)
    return items


def _title_matches(title: str, includes: list[str], excludes: list[str]) -> bool:
    t = title.lower()
    if includes and not any(k.lower() in t for k in includes):
        return False
    if excludes and any(k.lower() in t for k in excludes):
        return False
    return True


def _clean_url(url: str) -> str:
    return _html.unescape(str(url).strip())


def _is_image_url(url: str) -> bool:
    u = url.lower().split("?")[0].split("#")[0]
    return u.endswith(VALID_IMAGE_EXTS)


def _http_get_json(url: str, timeout_s: int = 20) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = resp.read()
    return json.loads(data.decode("utf-8", errors="replace"))


def _pick_best_from_media_metadata(media_meta: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    for _, m in (media_meta or {}).items():
        if not isinstance(m, dict) or m.get("e") != "Image":
            continue
        best_url = ""
        best_area = -1

        s = m.get("s") if isinstance(m.get("s"), dict) else None
        if s and "u" in s:
            u = _clean_url(s.get("u", ""))
            x = int(s.get("x") or 0)
            y = int(s.get("y") or 0)
            if u and _is_image_url(u) and x > 0 and y > 0:
                area = x * y
                if area > best_area:
                    best_area = area
                    best_url = u

        p_list = m.get("p") if isinstance(m.get("p"), list) else []
        for p in p_list:
            if not isinstance(p, dict):
                continue
            u = _clean_url(p.get("u", ""))
            x = int(p.get("x") or 0)
            y = int(p.get("y") or 0)
            if u and _is_image_url(u) and x > 0 and y > 0:
                area = x * y
                if area > best_area:
                    best_area = area
                    best_url = u

        if best_url:
            urls.append(best_url)
    return urls


def _extract_image_urls_from_post(d: dict[str, Any]) -> list[str]:
    if bool(d.get("is_gallery")):
        media_meta = d.get("media_metadata")
        if isinstance(media_meta, dict):
            return _pick_best_from_media_metadata(media_meta)

    url = _clean_url(d.get("url_overridden_by_dest") or d.get("url") or "")
    if url.startswith(("http://", "https://")) and _is_image_url(url):
        return [url]

    preview = d.get("preview")
    if isinstance(preview, dict):
        images = preview.get("images")
        if isinstance(images, list) and images:
            src = images[0].get("source") if isinstance(images[0], dict) else None
            if isinstance(src, dict) and src.get("url"):
                u = _clean_url(src["url"])
                if u.startswith(("http://", "https://")) and _is_image_url(u):
                    return [u]

    return []


def _build_listing_url(sub: str, listing: str, t: str, limit: int) -> str:
    listing = listing.lower()
    if listing not in {"hot", "top"}:
        _die("fetch: --listing must be hot|top")
    limit = max(1, min(100, int(limit)))
    base = f"https://www.reddit.com/r/{urllib.parse.quote(sub)}/{listing}.json"
    qs = {"limit": str(limit)}
    if listing == "top":
        t = t.lower()
        if t not in {"day", "week", "month", "year", "all"}:
            _die("fetch: --t must be day|week|month|year|all")
        qs["t"] = t
    return f"{base}?{urllib.parse.urlencode(qs)}"


def _fetch_subreddit_images(
    sub: str,
    listing: str,
    t: str,
    limit: int,
    flair: Optional[str],
    includes: list[str],
    excludes: list[str],
    excluded_urls: set[str],
) -> list[RedditImage]:
    api = _build_listing_url(sub=sub, listing=listing, t=t, limit=limit)
    payload = _http_get_json(api)
    children = payload.get("data", {}).get("children", []) or []
    out: list[RedditImage] = []

    for child in children:
        d = (child or {}).get("data") or {}
        title = str(d.get("title") or "").strip()
        if not title:
            continue

        if flair:
            post_flair = str(d.get("link_flair_text") or "").strip()
            if not post_flair or post_flair.lower() != flair.strip().lower():
                continue

        if not _title_matches(title, includes, excludes):
            continue

        urls = _extract_image_urls_from_post(d)
        if not urls:
            continue

        permalink = str(d.get("permalink") or "")
        post_url = f"https://www.reddit.com{permalink}" if permalink else ""
        created = int(d.get("created_utc") or 0)
        kind = "gallery" if bool(d.get("is_gallery")) else "single"

        for u in urls:
            if u in excluded_urls:
                continue
            if not u.startswith(("http://", "https://")) or not _is_image_url(u):
                continue
            out.append(
                RedditImage(
                    url=u,
                    title=title,
                    subreddit=sub,
                    post_url=post_url,
                    created_utc=created,
                    kind=kind,
                )
            )
    return out


def _load_db() -> list[dict[str, Any]]:
    return [x for x in _read_json_list(DB_JSON) if isinstance(x, dict)]


def _save_db(items: list[dict[str, Any]]) -> None:
    _write_json_atomic(DB_JSON, items)


def cmd_fetch(args: argparse.Namespace) -> None:
    subs = _norm_csv_arg(args.subs)
    if not subs:
        _die("fetch: --subs is required")

    excluded_urls = _read_excluded_urls()
    listing = str(args.listing or "hot").strip().lower()
    t = str(args.t or "month").strip().lower()
    limit = int(args.limit or 100)
    flair = (args.flair or "").strip() or None
    includes = _norm_csv_arg(args.include)
    excludes = _norm_csv_arg(args.exclude)

    collected: list[RedditImage] = []
    warnings: list[str] = []
    for sub in subs:
        try:
            collected.extend(
                _fetch_subreddit_images(
                    sub=sub,
                    listing=listing,
                    t=t,
                    limit=limit,
                    flair=flair,
                    includes=includes,
                    excludes=excludes,
                    excluded_urls=excluded_urls,
                )
            )
        except Exception as e:
            warnings.append(f"r/{sub}: {e}")

    # A database assembled from only some requested sources is not authoritative.
    # Preserve the previous DB/bag and fail so the caller can retry.
    if warnings:
        for msg in warnings:
            print(f"WARN|fetch|{msg}", file=sys.stderr)
        _die(f"fetch incomplete: {len(warnings)} source(s) failed")

    now = int(time.time())
    fresh: dict[str, dict[str, Any]] = {}
    for it in collected:
        fresh[it.url] = {
            "source": "reddit",
            "url": it.url,
            "title": it.title,
            "subreddit": it.subreddit,
            "post_url": it.post_url,
            "created_utc": it.created_utc,
            "kind": it.kind,
            "fetched_at": now,
            "source_listing": listing,
            "source_t": t if listing == "top" else "",
        }

    if args.append:
        for old in _load_db():
            u = str(old.get("url") or "")
            if u and u not in excluded_urls:
                fresh.setdefault(u, old)

    merged = list(fresh.values())
    merged.sort(key=lambda x: int(x.get("created_utc") or 0), reverse=True)
    _save_db(merged)

    db_urls = {str(x.get("url") or "") for x in merged}
    bag = [u for u in _read_json_list(BAG_JSON) if isinstance(u, str) and u in db_urls and u not in excluded_urls]
    _write_json_atomic(BAG_JSON, bag)

    print(f"OK|fetch|count={len(merged)}|warnings=0")

def _download_file(url: str, dest: Path, timeout_s: int = 35) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = resp.read()
    if len(data) < 1024:
        raise ValueError("download too small")

    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=dest.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.write_bytes(data)

    ext = filetype.guess(tmp)
    if ext:
        kind = ext.extension
        if kind not in {"jpeg","jpg", "png", "webp"}:
            tmp.unlink(missing_ok=True)
            raise ValueError(f"downloaded file is not a supported image: {kind}")
        os.replace(tmp, dest)
    else:
        tmp.unlink(missing_ok=True)
        raise ValueError("could not determine file type")


def _build_candidates(db: list[dict[str, Any]], excluded_urls: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for it in db:
        url = str(it.get("url") or "").strip()
        if not url or url in excluded_urls or not _is_image_url(url):
            continue
        out.append(it)
    return out


def _ensure_bag(candidates: list[dict[str, Any]], excluded_urls: set[str]) -> list[str]:
    cand_set = {str(it.get("url") or "").strip() for it in candidates if str(it.get("url") or "").strip()}
    cand_set = {u for u in cand_set if u not in excluded_urls}
    if not cand_set:
        _die("pick: no candidates; run fetch first")
    bag = [u for u in _read_json_list(BAG_JSON) if isinstance(u, str) and u in cand_set]
    if not bag:
        bag = list(cand_set)
        random.shuffle(bag)
        _write_json_atomic(BAG_JSON, bag)
    return bag


def cmd_pick(args: argparse.Namespace) -> None:
    retries = max(1, int(args.retries or 5))
    excluded_urls = _read_excluded_urls()
    db = _load_db()
    candidates = _build_candidates(db, excluded_urls)
    bag = _ensure_bag(candidates, excluded_urls)
    attempts = 0
    last_err = "unknown"

    while bag and attempts < retries:
        chosen_url = bag.pop(0)
        _write_json_atomic(BAG_JSON, bag)
        chosen = next((it for it in candidates if str(it.get("url") or "").strip() == chosen_url), {})
        attempts += 1
        try:
            _download_file(chosen_url, CHOSEN_JPG)
            meta = {
                "source": "reddit",
                "title": str(chosen.get("title") or "").strip(),
                "url": chosen_url,
                "subreddit": str(chosen.get("subreddit") or "").strip(),
                "post_url": str(chosen.get("post_url") or "").strip(),
                "kind": str(chosen.get("kind") or "").strip(),
                "created_utc": int(chosen.get("created_utc") or 0),
                "fetched_at": int(chosen.get("fetched_at") or 0),
                "listing": str(chosen.get("source_listing") or ""),
                "listing_period": str(chosen.get("source_t") or ""),
            }
            TMP_DIR.mkdir(parents=True, exist_ok=True)
            _write_json_atomic(CHOSEN_JSON, meta)
            print(f"OK|pick|url={chosen_url}")
            return
        except Exception as e:
            last_err = str(e)
            print(f"WARN|pick|url={chosen_url}|{e}", file=sys.stderr)

    _die(f"pick failed after {attempts} attempts: {last_err}")


def cmd_exclude(args: argparse.Namespace) -> None:
    url = str(args.url or "").strip()
    if not url:
        _die("exclude: --url is required")
    excluded = _read_excluded_urls()
    excluded.add(url)
    _write_excluded_urls(excluded)

    bag = [u for u in _read_json_list(BAG_JSON) if isinstance(u, str) and u != url]
    _write_json_atomic(BAG_JSON, bag)
    print(f"OK|exclude|url={url}")


def cmd_reset_bag(_: argparse.Namespace) -> None:
    _write_json_atomic(BAG_JSON, [])
    print("OK|reset-bag")


def cmd_stats(_: argparse.Namespace) -> None:
    db = _load_db()
    bag = _read_json_list(BAG_JSON)
    excluded = _read_excluded_urls()
    print(
        "OK|stats|"
        f"db={len(db)}|"
        f"bag={len([x for x in bag if isinstance(x, str)])}|"
        f"excluded={len(excluded)}"
    )


def cmd_prune(args: argparse.Namespace) -> None:
    max_age_days = max(1, int(args.max_age_days or 60))
    cutoff = int(time.time()) - (max_age_days * 86400)
    db = _load_db()
    kept = [x for x in db if int(x.get("created_utc") or x.get("fetched_at") or 0) >= cutoff]
    _save_db(kept)
    kept_urls = {str(x.get("url") or "") for x in kept}
    bag = [u for u in _read_json_list(BAG_JSON) if isinstance(u, str) and u in kept_urls]
    _write_json_atomic(BAG_JSON, bag)
    print(f"OK|prune|kept={len(kept)}|removed={len(db)-len(kept)}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="wall_v2.py")
    sub = p.add_subparsers(dest="cmd", required=True)

    pf = sub.add_parser("fetch")
    pf.add_argument("--subs", required=True)
    pf.add_argument("--listing", default="hot", choices=["hot", "top"])
    pf.add_argument("--t", default="month", choices=["day", "week", "month", "year", "all"])
    pf.add_argument("--limit", default=100, type=int)
    pf.add_argument("--flair", default="")
    pf.add_argument("--include", default="")
    pf.add_argument("--exclude", default="")
    pf.add_argument("--append", action="store_true")
    pf.set_defaults(fn=cmd_fetch)

    pp = sub.add_parser("pick")
    pp.add_argument("--retries", default=5, type=int)
    pp.set_defaults(fn=cmd_pick)

    pe = sub.add_parser("exclude")
    pe.add_argument("--url", required=True)
    pe.set_defaults(fn=cmd_exclude)

    pr = sub.add_parser("reset-bag")
    pr.set_defaults(fn=cmd_reset_bag)

    ps = sub.add_parser("stats")
    ps.set_defaults(fn=cmd_stats)

    ppn = sub.add_parser("prune")
    ppn.add_argument("--max-age-days", default=60, type=int)
    ppn.set_defaults(fn=cmd_prune)

    return p


def main(argv: list[str]) -> None:
    args = build_parser().parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main(sys.argv[1:])
