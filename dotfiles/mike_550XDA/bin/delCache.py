#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import sys


def bytes_for_file(path: Path) -> int:
    try:
        return path.stat(follow_symlinks=False).st_size if path.is_file() else 0
    except OSError:
        return 0


def clear_tree_contents(path: Path, *, protected: set[Path], dry_run: bool, verbose: bool) -> tuple[int, int]:
    """Return (successfully deleted bytes, failures). Only explicitly supplied trees are touched."""
    if not path.is_dir():
        return 0, 0
    deleted = failures = 0
    protected_resolved = {p.resolve(strict=False) for p in protected}

    for current, dirs, files in os.walk(path, topdown=True, followlinks=False):
        current_path = Path(current)
        dirs[:] = [d for d in dirs if (current_path / d).resolve(strict=False) not in protected_resolved]
        for name in files:
            item = current_path / name
            size = bytes_for_file(item)
            if dry_run:
                if verbose: print(f"[dry-run] Would delete: {item}")
                continue
            try:
                item.unlink()
            except OSError as exc:
                failures += 1
                print(f"Failed to delete {item}: {exc}", file=sys.stderr)
            else:
                deleted += size
                if verbose: print(f"Deleted: {item} ({size} bytes)")

    # Remove now-empty child directories, but never the allowlisted root itself.
    for current, dirs, _ in os.walk(path, topdown=False, followlinks=False):
        for name in dirs:
            item = Path(current) / name
            if item.resolve(strict=False) in protected_resolved:
                continue
            if dry_run:
                continue
            try:
                item.rmdir()
            except OSError:
                pass
    return deleted, failures


def allowed_cache_dirs(home: Path) -> list[tuple[Path, set[Path]]]:
    targets: list[tuple[Path, set[Path]]] = []
    main_cache = home / ".cache"
    targets.append((main_cache, {main_cache / "antidote"}))

    flatpak = home / ".var" / "app"
    if flatpak.is_dir():
        for app in flatpak.iterdir():
            if not app.is_dir():
                continue
            # Exact cache directory names only; never substring-match arbitrary paths.
            targets.append((app / "cache", set()))
            targets.append((app / ".cache", set()))

    # Browser morgues are an explicit second allowlist, not a generic name search.
    for base in (home / ".local/share/ice/firefox", home / ".librewolf"):
        if not base.is_dir():
            continue
        for candidate in base.rglob("morgue"):
            if candidate.is_dir() and candidate.name == "morgue":
                targets.append((candidate, set()))
    return targets


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Clear explicit user-cache allowlist targets.")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("-n", "--dry-run", action="store_true")
    args = parser.parse_args(argv)

    home = Path.home().resolve()
    total = failures = 0
    seen: set[Path] = set()
    for target, protected in allowed_cache_dirs(home):
        resolved = target.resolve(strict=False)
        if resolved in seen:
            continue
        seen.add(resolved)
        # Confinement: every target must remain beneath HOME.
        if resolved != home and home not in resolved.parents:
            print(f"Refusing cache target outside HOME: {target}", file=sys.stderr)
            failures += 1
            continue
        deleted, failed = clear_tree_contents(target, protected=protected, dry_run=args.dry_run, verbose=args.verbose)
        total += deleted
        failures += failed

    mode = "would delete" if args.dry_run else "successfully deleted"
    print(f"Total size {mode}: {total} bytes")
    if failures:
        print(f"Cleanup incomplete: {failures} deletion/inspection failure(s).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
