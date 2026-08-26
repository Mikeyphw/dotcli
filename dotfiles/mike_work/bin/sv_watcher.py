#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ctypes
import errno
import fcntl
import hashlib
import tempfile
import json
import os
import re
import shutil
import struct
import subprocess
import tarfile
import time
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

LIBC = ctypes.CDLL(None, use_errno=True)

IN_ATTRIB = 0x00000004
IN_CLOSE_WRITE = 0x00000008
IN_MOVED_TO = 0x00000080
IN_CREATE = 0x00000100
IN_ONLYDIR = 0x01000000

EVENT_STRUCT = struct.Struct("iIII")

ARCHIVE_EXTENSIONS = (
    ".tar.gz",
    ".tar.bz2",
    ".tar.xz",
    ".tgz",
    ".tbz2",
    ".txz",
    ".zip",
    ".tar",
    ".7z",
)

LEADING_TAG_RE = re.compile(r"^\([^)]*\)\s*")
VERSION_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")

DEFAULT_DEBOUNCE_SECONDS = 10.5
DEFAULT_RESCAN_SECONDS = 5.0
DEFAULT_FILE_READY_TIMEOUT = 20.0
DEFAULT_LOOP_SLEEP_SECONDS = 0.2
DEFAULT_MAX_RETRIES = 30

CACHE_FILE_NAME = ".sv_manifest_cache.json"
INVALID_ARCHIVE_FINGERPRINTS: dict[str, str] = {}



def lock_file_path(sv_dir: Path) -> Path:
    identity = str(sv_dir.expanduser().resolve(strict=False))
    key = hashlib.sha256(identity.encode()).hexdigest()[:20]
    root = Path(os.environ.get("XDG_RUNTIME_DIR") or os.environ.get("TMPDIR") or "/tmp") / "dotcli-sv-watcher"
    root.mkdir(parents=True, exist_ok=True)
    return root / f"{key}.lock"

@dataclass(frozen=True)
class ManifestInfo:
    name: str
    version: str
    unique_id: str
    unique_id_key: str


@dataclass(frozen=True)
class CachedArchive:
    path: str
    size: int
    mtime_ns: int
    sha256: str
    manifest: ManifestInfo


@dataclass
class PendingItem:
    first_seen: float
    last_seen: float
    retries: int = 0


def notify(summary: str, body: str = "") -> None:
    notify_send = shutil.which("notify-send")
    if not notify_send:
        return
    try:
        subprocess.run(
            [notify_send, "--app-name=SV Watcher", summary, body],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


def log(message: str) -> None:
    print(message, flush=True)


def sanitize_component(text: str) -> str:
    text = text.replace("/", "-").replace("\x00", "")
    text = re.sub(r"\s+", " ", text).strip()
    text = text.strip("._- ")
    return text


def normalize_version_text(version: str) -> str:
    version = sanitize_component(version)
    if version[:1].lower() == "v" and len(version) > 1 and version[1].isdigit():
        return version[1:]
    return version


def normalize_unique_id(unique_id: str) -> str:
    return sanitize_component(unique_id).casefold()


def smart_title_word(word: str) -> str:
    if not word:
        return word
    if any(ch.islower() for ch in word) and any(ch.isupper() for ch in word):
        return word
    if word.isupper() and len(word) <= 4:
        return word
    if "'" in word:
        parts = word.split("'")
        normalized_parts: list[str] = []
        for index, part in enumerate(parts):
            if not part:
                normalized_parts.append(part)
                continue
            if index > 0 and part.lower() in {"s", "t", "d", "ll", "re", "ve", "m"}:
                normalized_parts.append(part.lower())
                continue
            if any(ch.islower() for ch in part) and any(ch.isupper() for ch in part):
                normalized_parts.append(part)
                continue
            if part.isupper() and len(part) <= 4:
                normalized_parts.append(part)
                continue
            normalized_parts.append(part[:1].upper() + part[1:].lower())
        return "'".join(normalized_parts)
    return word[:1].upper() + word[1:].lower()


def smart_title_case(text: str) -> str:
    text = sanitize_component(text)

    def repl(match: re.Match[str]) -> str:
        return smart_title_word(match.group(0))

    return re.sub(r"[A-Za-zÀ-ÖØ-öø-ÿ]+(?:'[A-Za-zÀ-ÖØ-öø-ÿ]+)*", repl, text)


def _prerelease_key(text: str) -> tuple[tuple[int, object], ...]:
    tokens = VERSION_TOKEN_RE.findall(text)
    return tuple((0, int(token)) if token.isdigit() else (1, token.casefold()) for token in tokens)


def _semantic_version(version: str) -> tuple[tuple[int, ...], int, tuple[tuple[int, object], ...]] | None:
    normalized = normalize_version_text(version)
    match = re.fullmatch(r"(\d+(?:\.\d+)*)(?:[-_.]?([A-Za-z][A-Za-z0-9._-]*))?(?:\+.*)?", normalized)
    if not match:
        return None
    core = tuple(int(part) for part in match.group(1).split("."))
    prerelease = match.group(2)
    # Stable release sorts after any prerelease with the same numeric core.
    return core, 1 if prerelease is None else 0, () if prerelease is None else _prerelease_key(prerelease)


def compare_versions(left: str, right: str) -> int:
    left_sem = _semantic_version(left)
    right_sem = _semantic_version(right)
    if left_sem is not None and right_sem is not None:
        max_core = max(len(left_sem[0]), len(right_sem[0]))
        left_core = left_sem[0] + (0,) * (max_core - len(left_sem[0]))
        right_core = right_sem[0] + (0,) * (max_core - len(right_sem[0]))
        left_key = (left_core, left_sem[1], left_sem[2])
        right_key = (right_core, right_sem[1], right_sem[2])
        return (left_key > right_key) - (left_key < right_key)

    # Conservative deterministic fallback for non-semver historical versions.
    def legacy_key(value: str) -> tuple[tuple[int, object], ...]:
        parts = VERSION_TOKEN_RE.findall(normalize_version_text(value))
        return tuple((0, int(part)) if part.isdigit() else (1, part.casefold()) for part in parts)

    left_key = legacy_key(left)
    right_key = legacy_key(right)
    return (left_key > right_key) - (left_key < right_key)


def split_archive_name(filename: str) -> tuple[str, str]:
    lower = filename.lower()
    for ext in sorted(ARCHIVE_EXTENSIONS, key=len, reverse=True):
        if lower.endswith(ext):
            return filename[: -len(ext)], filename[-len(ext) :]
    return filename, ""


def is_archive(path: Path) -> bool:
    name = path.name.lower()
    return any(name.endswith(ext) for ext in ARCHIVE_EXTENSIONS)


def should_ignore(path: Path, sv_dir: Path) -> bool:
    if path.parent == sv_dir:
        return True
    if path.name.startswith("."):
        return True
    if path.name == CACHE_FILE_NAME:
        return True
    if not path.exists():
        return True
    if not path.is_file():
        return True
    if not is_archive(path):
        return True
    return False


def build_destination_name(source_path: Path, manifest: ManifestInfo) -> str:
    _stem, ext = split_archive_name(source_path.name)
    return f"{smart_title_case(manifest.name)}_{manifest.version}{ext.lower()}"


def unique_destination(path: Path) -> Path:
    if not path.exists():
        return path
    stem, ext = split_archive_name(path.name)
    counter = 1
    while True:
        candidate = path.with_name(f"{stem} ({counter}){ext}")
        if not candidate.exists():
            return candidate
        counter += 1


def file_is_ready(path: Path, timeout: float) -> bool:
    deadline = time.time() + timeout
    last_size: int | None = None
    stable_count = 0

    while time.time() < deadline:
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            return False

        if size == last_size:
            stable_count += 1
            if stable_count >= 2:
                return True
        else:
            last_size = size
            stable_count = 0

        time.sleep(0.25)

    return False


def clean_jsonc(text: str) -> str:
    result: list[str] = []
    i = 0
    length = len(text)
    in_string = False
    escape = False

    while i < length:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < length else ""

        if in_string:
            result.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            result.append(ch)
            i += 1
            continue

        if ch == "/" and nxt == "/":
            i += 2
            while i < length and text[i] not in "\r\n":
                i += 1
            continue

        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < length and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            if i + 1 < length:
                i += 2
            continue

        result.append(ch)
        i += 1

    no_comments = "".join(result)

    result = []
    i = 0
    length = len(no_comments)
    in_string = False
    escape = False

    while i < length:
        ch = no_comments[i]

        if in_string:
            result.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            result.append(ch)
            i += 1
            continue

        if ch == ",":
            j = i + 1
            while j < length and no_comments[j] in " \t\r\n":
                j += 1
            if j < length and no_comments[j] in "}]":
                i += 1
                continue

        result.append(ch)
        i += 1

    return "".join(result)


def load_manifest_json_lenient(raw_text: str, source_name: str) -> dict:
    cleaned = clean_jsonc(raw_text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"invalid manifest json: {source_name} "
            f"(line {exc.lineno}, column {exc.colno}): {exc.msg}"
        ) from exc

    if not isinstance(data, dict):
        raise ValueError(f"invalid manifest json: {source_name} (root must be an object)")

    return data


def casefold_keys(value: object) -> object:
    if isinstance(value, dict):
        normalized: dict[object, object] = {}
        for key, item in value.items():
            normalized_key = str(key).casefold() if isinstance(key, str) else key
            normalized[normalized_key] = casefold_keys(item)
        return normalized
    if isinstance(value, list):
        return [casefold_keys(item) for item in value]
    return value


def read_manifest_text_from_zip(path: Path) -> str | None:
    with zipfile.ZipFile(path) as zf:
        candidates = [
            info
            for info in zf.infolist()
            if (name := info.filename.replace("\\", "/").rstrip("/"))
            and name.split("/")[-1].lower() == "manifest.json"
        ]
        if len(candidates) > 1:
            names = ", ".join(sorted(info.filename for info in candidates))
            raise ValueError(f"ambiguous archive identity; multiple manifest.json files: {names}")
        if not candidates:
            return None
        with zf.open(candidates[0], "r") as handle:
            return handle.read().decode("utf-8-sig", errors="replace")


def read_manifest_text_from_tar(path: Path) -> str | None:
    with tarfile.open(path) as tf:
        candidates = [
            member
            for member in tf.getmembers()
            if (name := member.name.replace("\\", "/").rstrip("/"))
            and name.split("/")[-1].lower() == "manifest.json"
        ]
        if len(candidates) > 1:
            names = ", ".join(sorted(member.name for member in candidates))
            raise ValueError(f"ambiguous archive identity; multiple manifest.json files: {names}")
        if not candidates:
            return None
        handle = tf.extractfile(candidates[0])
        if handle is None:
            return None
        return handle.read().decode("utf-8-sig", errors="replace")


def read_manifest_text_from_7z(path: Path) -> str | None:
    tool = shutil.which("7z") or shutil.which("7zz")
    if not tool:
        return None

    try:
        listing = subprocess.run(
            [tool, "l", "-slt", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if listing.returncode != 0:
            return None

        manifest_paths: list[str] = []
        for line in listing.stdout.splitlines():
            if not line.startswith("Path = "):
                continue
            candidate = line.removeprefix("Path = ").strip()
            normalized = candidate.replace("\\", "/").rstrip("/")
            if normalized and normalized.split("/")[-1].lower() == "manifest.json":
                manifest_paths.append(candidate)

        if len(manifest_paths) > 1:
            raise ValueError(
                "ambiguous archive identity; multiple manifest.json files: "
                + ", ".join(sorted(manifest_paths))
            )
        if not manifest_paths:
            return None
        manifest_path = manifest_paths[0]

        extracted = subprocess.run(
            [tool, "e", "-so", str(path), manifest_path],
            capture_output=True,
            check=False,
        )
        if extracted.returncode != 0:
            return None

        return extracted.stdout.decode("utf-8-sig", errors="replace")
    except Exception:
        return None


def read_manifest_text(path: Path) -> str | None:
    try:
        if zipfile.is_zipfile(path):
            return read_manifest_text_from_zip(path)
        if tarfile.is_tarfile(path):
            return read_manifest_text_from_tar(path)
        if path.suffix.lower() == ".7z":
            return read_manifest_text_from_7z(path)
    except Exception as exc:
        log(f"[warn] failed reading manifest from '{path}': {exc}")
    return None


def manifest_from_archive(path: Path) -> ManifestInfo | None:
    raw_text = read_manifest_text(path)
    if not raw_text:
        log(f"[skip] no manifest found: {path.name}")
        return None

    try:
        data = load_manifest_json_lenient(raw_text, path.name)
    except ValueError as exc:
        log(f"[skip] {exc}")
        return None

    normalized = casefold_keys(data)
    if not isinstance(normalized, dict):
        log(f"[skip] invalid manifest json: {path.name} (root must be an object)")
        return None

    name = LEADING_TAG_RE.sub(
        "",
        sanitize_component(str(normalized.get("name", "")).strip()),
    ).strip()
    version = normalize_version_text(str(normalized.get("version", "")).strip())
    unique_id = sanitize_component(str(normalized.get("uniqueid", "")).strip())
    unique_id_key = normalize_unique_id(unique_id)

    if not name or not version or not unique_id or not unique_id_key:
        log(f"[skip] missing Name/Version/UniqueID in manifest: {path.name}")
        return None

    return ManifestInfo(
        name=name,
        version=version,
        unique_id=unique_id,
        unique_id_key=unique_id_key,
    )


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def cache_file_path(sv_dir: Path) -> Path:
    return sv_dir / CACHE_FILE_NAME


def load_cache(sv_dir: Path) -> dict[str, CachedArchive]:
    path = cache_file_path(sv_dir)
    if not path.exists():
        return {}

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}

    cache: dict[str, CachedArchive] = {}
    if not isinstance(raw, dict):
        return cache

    for key, item in raw.items():
        try:
            manifest_raw = item["manifest"]
            manifest = ManifestInfo(
                name=str(manifest_raw["name"]),
                version=str(manifest_raw["version"]),
                unique_id=str(manifest_raw["unique_id"]),
                unique_id_key=str(manifest_raw["unique_id_key"]),
            )
            sha256 = item["sha256"]
            if not isinstance(sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", sha256):
                raise ValueError("invalid cache sha256")
            cache[key] = CachedArchive(
                path=str(item["path"]),
                size=int(item["size"]),
                mtime_ns=int(item["mtime_ns"]),
                sha256=sha256,
                manifest=manifest,
            )
        except Exception:
            continue

    return cache


def save_cache(sv_dir: Path, cache: dict[str, CachedArchive]) -> None:
    path = cache_file_path(sv_dir)
    payload = {
        key: {
            "path": item.path,
            "size": item.size,
            "mtime_ns": item.mtime_ns,
            "sha256": item.sha256,
            "manifest": asdict(item.manifest),
        }
        for key, item in cache.items()
    }
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    os.replace(tmp_path, path)


def refresh_sv_cache(sv_dir: Path, cache: dict[str, CachedArchive]) -> dict[str, CachedArchive]:
    refreshed: dict[str, CachedArchive] = {}

    for path in sorted(sv_dir.iterdir(), key=lambda p: p.name.lower()):
        if not path.is_file():
            continue
        if path.name.startswith("."):
            continue
        if path.name == CACHE_FILE_NAME:
            continue
        if not is_archive(path):
            continue

        stat = path.stat()
        key = str(path.resolve())
        cached = cache.get(key)
        digest = file_sha256(path)

        if (
            cached
            and cached.size == stat.st_size
            and cached.mtime_ns == stat.st_mtime_ns
            and cached.sha256 == digest
        ):
            refreshed[key] = cached
            continue

        manifest = manifest_from_archive(path)
        if manifest is None:
            continue

        refreshed[key] = CachedArchive(
            path=key,
            size=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
            sha256=digest,
            manifest=manifest,
        )

    save_cache(sv_dir, refreshed)
    return refreshed


def evict_from_cache(cache: dict[str, CachedArchive], path: Path) -> None:
    cache.pop(str(path.resolve()), None)


def add_to_cache(cache: dict[str, CachedArchive], path: Path, manifest: ManifestInfo) -> None:
    stat = path.stat()
    cache[str(path.resolve())] = CachedArchive(
        path=str(path.resolve()),
        size=stat.st_size,
        mtime_ns=stat.st_mtime_ns,
        sha256=file_sha256(path),
        manifest=manifest,
    )


def find_existing_by_unique_id(sv_cache: dict[str, CachedArchive], unique_id_key: str) -> list[CachedArchive]:
    return [item for item in sv_cache.values() if item.manifest.unique_id_key == unique_id_key]


def remove_file_if_exists(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def move_or_replace_archive(
    incoming_path: Path,
    sv_dir: Path,
    sv_cache: dict[str, CachedArchive],
) -> tuple[str, str]:
    manifest = manifest_from_archive(incoming_path)
    if manifest is None:
        raise ValueError("archive has no valid manifest metadata")

    existing = find_existing_by_unique_id(sv_cache, manifest.unique_id_key)

    for item in existing:
        if compare_versions(item.manifest.version, manifest.version) > 0:
            remove_file_if_exists(incoming_path)
            log(
                f"[skipped] deleted incoming {incoming_path.name}; "
                f"newer existing version {item.manifest.version} for {manifest.unique_id}"
            )
            return ("skipped", f"{smart_title_case(manifest.name)}_{manifest.version}")

    sv_dir.mkdir(parents=True, exist_ok=True)
    destination = unique_destination(sv_dir / build_destination_name(incoming_path, manifest))
    original_cache = dict(sv_cache)
    quarantined: list[tuple[Path, Path]] = []
    moved_incoming = False

    try:
        # Publish the validated incoming archive before touching the previous good files.
        shutil.move(str(incoming_path), str(destination))
        moved_incoming = True

        # Rename previous versions aside rather than deleting them. These same-filesystem
        # renames are reversible until the new cache state has been durably published.
        for item in existing:
            existing_path = Path(item.path)
            if not existing_path.exists():
                continue
            fd, quarantine_name = tempfile.mkstemp(
                prefix=f".{existing_path.name}.replaced.",
                suffix=".bak",
                dir=existing_path.parent,
            )
            os.close(fd)
            quarantine_path = Path(quarantine_name)
            quarantine_path.unlink()
            os.replace(existing_path, quarantine_path)
            quarantined.append((existing_path, quarantine_path))
            evict_from_cache(sv_cache, existing_path)

        add_to_cache(sv_cache, destination, manifest)
        save_cache(sv_dir, sv_cache)
    except Exception:
        sv_cache.clear()
        sv_cache.update(original_cache)
        for original_path, quarantine_path in reversed(quarantined):
            if quarantine_path.exists() and not original_path.exists():
                os.replace(quarantine_path, original_path)
        if moved_incoming and destination.exists() and not incoming_path.exists():
            shutil.move(str(destination), str(incoming_path))
        raise

    # Cache publication is the commit point. Cleanup failures are non-destructive: leave
    # a hidden recovery copy rather than risking loss of either the old or new archive.
    for original_path, quarantine_path in quarantined:
        try:
            quarantine_path.unlink()
            log(f"[replaced] removed {original_path.name}")
        except OSError as exc:
            log(f"[warning] retained recovery copy {quarantine_path.name}: {exc}")

    log(f"[moved] {incoming_path.name} -> {destination.name}")
    return ("moved", destination.name)


def inotify_init_nonblock() -> int:
    fd = LIBC.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if fd < 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))
    return fd


def inotify_add_watch(fd: int, path: str, mask: int) -> int:
    wd = LIBC.inotify_add_watch(fd, path.encode(), mask)
    if wd < 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), path)
    return wd


def read_inotify_events(fd: int) -> list[tuple[int, int, int, str]]:
    events: list[tuple[int, int, int, str]] = []

    while True:
        try:
            data = os.read(fd, 4096)
            if not data:
                break
        except BlockingIOError:
            break
        except OSError as exc:
            if exc.errno == errno.EAGAIN:
                break
            raise

        offset = 0
        while offset + EVENT_STRUCT.size <= len(data):
            wd, mask, cookie, length = EVENT_STRUCT.unpack_from(data, offset)
            offset += EVENT_STRUCT.size
            raw_name = data[offset : offset + length]
            offset += length
            name = raw_name.split(b"\x00", 1)[0].decode(errors="ignore")
            events.append((wd, mask, cookie, name))

    return events


def enqueue_candidate(path: Path, sv_dir: Path, pending: dict[Path, PendingItem]) -> bool:
    if path.parent == sv_dir:
        return False
    if path.name.startswith("."):
        return False
    if path.name == CACHE_FILE_NAME:
        return False
    if not is_archive(path):
        return False
    try:
        digest = file_sha256(path)
    except OSError:
        return False
    key = str(path.resolve())
    if INVALID_ARCHIVE_FINGERPRINTS.get(key) == digest:
        return False
    if key in INVALID_ARCHIVE_FINGERPRINTS:
        INVALID_ARCHIVE_FINGERPRINTS.pop(key, None)

    now = time.time()
    item = pending.get(path)
    if item is None:
        pending[path] = PendingItem(first_seen=now, last_seen=now, retries=0)
        return True

    item.last_seen = now
    return False


def scan_downloads(downloads_dir: Path, sv_dir: Path, pending: dict[Path, PendingItem]) -> int:
    added = 0
    for path in sorted(downloads_dir.iterdir(), key=lambda p: p.name.lower()):
        if enqueue_candidate(path, sv_dir, pending):
            added += 1
    return added


def send_batch_notification(moved_names: list[str], skipped_names: list[str]) -> None:
    if not moved_names and not skipped_names:
        log("[batch] nothing moved")
        return

    parts: list[str] = []
    if moved_names:
        parts.append(f"moved {len(moved_names)}")
    if skipped_names:
        parts.append(f"skipped {len(skipped_names)}")

    summary = f"SV watcher {'; '.join(parts)}"
    preview_names = moved_names if moved_names else skipped_names
    preview = ", ".join(preview_names[:5])
    extra = len(preview_names) - 5
    body = preview if extra <= 0 else f"{preview} … +{extra} more"

    log(f"[batch] {summary}: {body}")
    notify(summary, body)


def process_batch(
    batch_paths: list[Path],
    pending: dict[Path, PendingItem],
    sv_dir: Path,
    sv_cache: dict[str, CachedArchive],
    file_ready_timeout: float,
    max_retries: int,
    assume_ready: bool = False,
) -> None:
    moved_names: list[str] = []
    skipped_names: list[str] = []

    for path in batch_paths:
        item = pending.get(path)
        if item is None:
            continue

        if should_ignore(path, sv_dir):
            log(f"[skip] ignored: {path.name}")
            pending.pop(path, None)
            continue

        if not assume_ready and not file_is_ready(path, timeout=file_ready_timeout):
            item.retries += 1
            log(f"[wait] not ready yet: {path.name} (retry {item.retries}/{max_retries})")
            if item.retries > max_retries:
                log(f"[dropped] gave up waiting for {path.name}")
                pending.pop(path, None)
            continue

        manifest = manifest_from_archive(path)
        if manifest is None:
            try:
                INVALID_ARCHIVE_FINGERPRINTS[str(path.resolve())] = file_sha256(path)
            except OSError:
                pass
            pending.pop(path, None)
            continue

        try:
            action, shown_name = move_or_replace_archive(path, sv_dir, sv_cache)
            pending.pop(path, None)
            if action == "moved":
                moved_names.append(shown_name)
            else:
                skipped_names.append(shown_name)
        except Exception as exc:
            item.retries += 1
            log(f"[error] failed to process '{path}': {exc}")
            if item.retries > max_retries:
                pending.pop(path, None)

    send_batch_notification(moved_names, skipped_names)


def acquire_lock(lock_path: Path) -> object:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("another sv_watcher instance is already running")
    handle.seek(0)
    handle.truncate()
    handle.write(f"{os.getpid()}\n")
    handle.flush()
    return handle


def run_once(
    downloads_dir: Path,
    sv_dir: Path,
    sv_cache: dict[str, CachedArchive],
    file_ready_timeout: float,
    max_retries: int,
) -> int:
    pending: dict[Path, PendingItem] = {}
    queued = scan_downloads(downloads_dir, sv_dir, pending)
    log(f"[once] queued {queued} files from {downloads_dir}")

    if not pending:
        log("[once] nothing to do")
        return 0

    batch_paths = sorted(pending.keys(), key=lambda p: p.name.lower())
    process_batch(
        batch_paths=batch_paths,
        pending=pending,
        sv_dir=sv_dir,
        sv_cache=sv_cache,
        file_ready_timeout=file_ready_timeout,
        max_retries=max_retries,
        assume_ready=False,
    )

    if pending:
        leftovers = ", ".join(path.name for path in sorted(pending.keys(), key=lambda p: p.name.lower()))
        log(f"[once] left pending: {leftovers}")
        return 1
    return 0


def run_watcher(
    downloads_dir: Path,
    sv_dir: Path,
    sv_cache: dict[str, CachedArchive],
    debounce_seconds: float,
    rescan_seconds: float,
    file_ready_timeout: float,
    loop_sleep_seconds: float,
    max_retries: int,
) -> int:
    pending: dict[Path, PendingItem] = {}

    startup_added = scan_downloads(downloads_dir, sv_dir, pending)
    log(f"[startup] queued {startup_added} files from {downloads_dir}")

    last_enqueue_time = time.time() if pending else None
    last_rescan_time = time.time()

    fd = inotify_init_nonblock()
    try:
        inotify_add_watch(
            fd,
            str(downloads_dir),
            IN_CREATE | IN_CLOSE_WRITE | IN_MOVED_TO | IN_ATTRIB | IN_ONLYDIR,
        )

        log(f"[watching] {downloads_dir}")
        notify("SV watcher started", str(downloads_dir))

        while True:
            had_activity = False

            for _wd, mask, _cookie, name in read_inotify_events(fd):
                if not name:
                    continue
                if not (mask & (IN_CREATE | IN_CLOSE_WRITE | IN_MOVED_TO | IN_ATTRIB)):
                    continue
                if enqueue_candidate(downloads_dir / name, sv_dir, pending):
                    had_activity = True

            now = time.time()

            if now - last_rescan_time >= rescan_seconds:
                if scan_downloads(downloads_dir, sv_dir, pending) > 0:
                    had_activity = True
                last_rescan_time = now

            if had_activity:
                last_enqueue_time = now

            if pending and last_enqueue_time is None:
                last_enqueue_time = now

            if pending and last_enqueue_time is not None and (now - last_enqueue_time) >= debounce_seconds:
                batch_paths = sorted(pending.keys(), key=lambda p: p.name.lower())
                process_batch(
                    batch_paths=batch_paths,
                    pending=pending,
                    sv_dir=sv_dir,
                    sv_cache=sv_cache,
                    file_ready_timeout=file_ready_timeout,
                    max_retries=max_retries,
                    assume_ready=False,
                )
                last_enqueue_time = time.time() if pending else None

            time.sleep(loop_sleep_seconds)
    finally:
        os.close(fd)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Watch ~/Downloads and move SMAPI archives to ~/Downloads/SV.")
    parser.add_argument("--once", action="store_true", help="Run once on ~/Downloads without inotify/systemd.")
    parser.add_argument("--downloads-dir", default=str(Path.home() / "Downloads"))
    parser.add_argument("--sv-dir", default=None, help="Default: <downloads-dir>/SV")
    parser.add_argument("--debounce", type=float, default=DEFAULT_DEBOUNCE_SECONDS)
    parser.add_argument("--rescan", type=float, default=DEFAULT_RESCAN_SECONDS)
    parser.add_argument("--ready-timeout", type=float, default=DEFAULT_FILE_READY_TIMEOUT)
    parser.add_argument("--loop-sleep", type=float, default=DEFAULT_LOOP_SLEEP_SECONDS)
    parser.add_argument("--max-retries", type=int, default=DEFAULT_MAX_RETRIES)
    return parser.parse_args()


def main() -> int:
    if os.name != "posix":
        raise SystemExit("unix/linux only")

    args = parse_args()
    numeric_rules = {
        "--debounce": (args.debounce, 0.0, False),
        "--rescan": (args.rescan, 0.0, True),
        "--ready-timeout": (args.ready_timeout, 0.0, True),
        "--loop-sleep": (args.loop_sleep, 0.0, True),
    }
    for name, (value, floor, strict) in numeric_rules.items():
        if value < floor or (strict and value <= floor):
            raise SystemExit(f"{name} must be {'> 0' if strict else '>= 0'}")
    if args.max_retries < 0:
        raise SystemExit("--max-retries must be >= 0")

    downloads_dir = Path(args.downloads_dir).expanduser().resolve()
    if not downloads_dir.is_dir():
        raise SystemExit(f"Downloads directory not found: {downloads_dir}")
    sv_dir = Path(args.sv_dir).expanduser().resolve() if args.sv_dir else downloads_dir / "SV"
    if sv_dir == downloads_dir:
        raise SystemExit("--sv-dir must differ from --downloads-dir")
    sv_dir.mkdir(parents=True, exist_ok=True)

    _lock_handle = acquire_lock(lock_file_path(sv_dir))
    sv_cache = refresh_sv_cache(sv_dir, load_cache(sv_dir))

    if args.once:
        return run_once(
            downloads_dir=downloads_dir,
            sv_dir=sv_dir,
            sv_cache=sv_cache,
            file_ready_timeout=args.ready_timeout,
            max_retries=args.max_retries,
        )

    return run_watcher(
        downloads_dir=downloads_dir,
        sv_dir=sv_dir,
        sv_cache=sv_cache,
        debounce_seconds=args.debounce,
        rescan_seconds=args.rescan,
        file_ready_timeout=args.ready_timeout,
        loop_sleep_seconds=args.loop_sleep,
        max_retries=args.max_retries,
    )


if __name__ == "__main__":
    raise SystemExit(main())
