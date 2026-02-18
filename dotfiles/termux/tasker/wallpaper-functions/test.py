# tests/test_wall.py
"""
pytest tests for:
  $TERMUX__HOME/.termux/tasker/wallpaper-functions/wall.py

Run:
  pytest -q
"""

from __future__ import annotations

import io
import json
import os
import types
import urllib.request
from dataclasses import dataclass
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest


def _load_wall_module() -> types.ModuleType:
    wall_path = Path(os.environ["TERMUX__HOME"]) / ".termux" / "tasker" / "wallpaper-functions" / "wall.py"
    if not wall_path.exists():
        raise FileNotFoundError(f"wall.py not found at: {wall_path}")
    return SourceFileLoader("wall", str(wall_path)).load_module()  # noqa: S314 (local path)


@dataclass
class _FakeHTTPResponse:
    data: bytes

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self) -> bytes:
        return self.data


def _make_reddit_listing_payload(posts: list[dict]) -> dict:
    return {
        "kind": "Listing",
        "data": {
            "children": [{"kind": "t3", "data": p} for p in posts],
        },
    }


def _patch_module_paths(monkeypatch: pytest.MonkeyPatch, wall: types.ModuleType, tmp_path: Path) -> None:
    """
    Redirects all filesystem paths used by wall.py into tmp_path so tests are hermetic.
    """
    monkeypatch.setattr(wall, "DB_JSON", tmp_path / "reddit_wallpapers.json", raising=True)
    monkeypatch.setattr(wall, "BAG_JSON", tmp_path / "reddit_wallpapers_bag.json", raising=True)
    monkeypatch.setattr(wall, "EXCLUDED_TXT", tmp_path / "excluded.txt", raising=True)

    tmp_dir = tmp_path / "external_tmp"
    monkeypatch.setattr(wall, "TMP_DIR", tmp_dir, raising=True)
    monkeypatch.setattr(wall, "CHOSEN_JPG", tmp_dir / "chosen.jpg", raising=True)
    monkeypatch.setattr(wall, "CHOSEN_JSON", tmp_dir / "chosen.json", raising=True)


def test_is_image_url() -> None:
    wall = _load_wall_module()
    assert wall._is_image_url("https://x/y.jpg")
    assert wall._is_image_url("https://x/y.jpeg?abc=1")
    assert wall._is_image_url("https://x/y.png#frag")
    assert wall._is_image_url("https://x/y.webp")
    assert not wall._is_image_url("https://x/y.gif")
    assert not wall._is_image_url("https://x/y")


def test_extract_single_image_url_from_post() -> None:
    wall = _load_wall_module()
    post = {
        "url_overridden_by_dest": "https://i.redd.it/abc123.png",
        "is_gallery": False,
    }
    urls = wall._extract_image_urls_from_post(post)
    assert urls == ["https://i.redd.it/abc123.png"]


def test_extract_gallery_best_resolution() -> None:
    wall = _load_wall_module()
    post = {
        "is_gallery": True,
        "media_metadata": {
            "id1": {
                "e": "Image",
                "s": {"u": "https://i.redd.it/src1.jpg", "x": 4000, "y": 2000},
                "p": [
                    {"u": "https://i.redd.it/p1.jpg", "x": 1000, "y": 500},
                ],
            },
            "id2": {
                "e": "Image",
                "p": [
                    {"u": "https://i.redd.it/p2_small.jpg", "x": 800, "y": 600},
                    {"u": "https://i.redd.it/p2_big.jpg", "x": 2000, "y": 1500},
                ],
            },
        },
    }
    urls = wall._extract_image_urls_from_post(post)
    # Expect best per gallery item
    assert "https://i.redd.it/src1.jpg" in urls
    assert "https://i.redd.it/p2_big.jpg" in urls
    assert len(urls) == 2


def test_cmd_fetch_writes_db_and_prunes_bag(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    wall = _load_wall_module()
    _patch_module_paths(monkeypatch, wall, tmp_path)

    # Pre-create a bag with a stale URL to ensure prune happens
    wall.BAG_JSON.write_text(json.dumps(["https://stale.example/x.jpg"], indent=2), encoding="utf-8")

    posts = [
        {
            "title": "Nice wallpaper",
            "url_overridden_by_dest": "https://i.redd.it/a.jpg",
            "permalink": "/r/wallpapers/comments/1/a/",
            "created_utc": 123,
            "is_gallery": False,
        },
        {
            "title": "Gallery post",
            "is_gallery": True,
            "media_metadata": {
                "gid": {
                    "e": "Image",
                    "s": {"u": "https://i.redd.it/g.jpg", "x": 3000, "y": 2000},
                }
            },
            "permalink": "/r/wallpapers/comments/2/g/",
            "created_utc": 456,
        },
    ]
    payload = _make_reddit_listing_payload(posts)

    def fake_urlopen(req: urllib.request.Request, timeout: int = 20):
        # Reddit API call only in this test
        assert "reddit.com/r/wallpapers" in req.full_url
        return _FakeHTTPResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen, raising=True)

    args = types.SimpleNamespace(
        subs="wallpapers",
        listing="top",
        t="month",
        limit=50,
        flair="",
        include="",
        exclude="",
        append=False,
        fn=wall.cmd_fetch,
    )

    wall.cmd_fetch(args)

    db = json.loads(wall.DB_JSON.read_text(encoding="utf-8"))
    assert isinstance(db, list)
    urls = {x["url"] for x in db}
    assert "https://i.redd.it/a.jpg" in urls
    assert "https://i.redd.it/g.jpg" in urls

    bag = json.loads(wall.BAG_JSON.read_text(encoding="utf-8"))
    # Pruned: stale removed, bag may be empty after fetch (your script prunes only)
    assert "https://stale.example/x.jpg" not in bag


def test_cmd_pick_uses_no_repeat_bag(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    wall = _load_wall_module()
    _patch_module_paths(monkeypatch, wall, tmp_path)

    # Seed DB with 3 candidates
    db_items = [
        {"url": "https://i.redd.it/1.jpg", "title": "1", "subreddit": "x", "post_url": "", "kind": "single"},
        {"url": "https://i.redd.it/2.jpg", "title": "2", "subreddit": "x", "post_url": "", "kind": "single"},
        {"url": "https://i.redd.it/3.jpg", "title": "3", "subreddit": "x", "post_url": "", "kind": "single"},
    ]
    wall.DB_JSON.write_text(json.dumps(db_items, indent=2), encoding="utf-8")

    # Avoid real downloads: patch _download_file to just write something
    def fake_download(url: str, dest: Path, timeout_s: int = 35) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"fake-image")

    monkeypatch.setattr(wall, "_download_file", fake_download, raising=True)

    # Stabilize shuffle for deterministic test
    def fake_shuffle(seq):
        # keep stable order
        return None

    monkeypatch.setattr(wall.random, "shuffle", fake_shuffle, raising=True)

    args = types.SimpleNamespace(fn=wall.cmd_pick)

    wall.cmd_pick(args)
    first = json.loads(wall.CHOSEN_JSON.read_text(encoding="utf-8"))["url"]
    bag_after_first = json.loads(wall.BAG_JSON.read_text(encoding="utf-8"))
    assert first in {"https://i.redd.it/1.jpg", "https://i.redd.it/2.jpg", "https://i.redd.it/3.jpg"}
    assert first not in bag_after_first  # popped from bag
    assert len(bag_after_first) == 2

    wall.cmd_pick(args)
    second = json.loads(wall.CHOSEN_JSON.read_text(encoding="utf-8"))["url"]
    assert second != first
    bag_after_second = json.loads(wall.BAG_JSON.read_text(encoding="utf-8"))
    assert len(bag_after_second) == 1


def test_die_triggers_notification(monkeypatch: pytest.MonkeyPatch) -> None:
    wall = _load_wall_module()

    seen = {"msg": None}

    def fake_notify_error(msg: str) -> None:
        seen["msg"] = msg

    monkeypatch.setattr(wall, "_notify_error", fake_notify_error, raising=True)

    with pytest.raises(SystemExit):
        wall._die("boom", code=7)

    assert seen["msg"] == "boom"


def test_main_unhandled_exception_notifies(monkeypatch: pytest.MonkeyPatch) -> None:
    wall = _load_wall_module()

    seen = {"msg": None}

    def fake_notify_error(msg: str) -> None:
        seen["msg"] = msg

    monkeypatch.setattr(wall, "_notify_error", fake_notify_error, raising=True)

    def boom(_args):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(wall, "cmd_pick", boom, raising=True)

    # Parse args so main routes to pick
    with pytest.raises(RuntimeError):
        wall.main(["pick"])

    assert seen["msg"] is not None
    assert "kaboom" in seen["msg"]
