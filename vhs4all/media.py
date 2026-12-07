"""Where the movies are: find the content drive, remember a choice made in Settings.

Order:
  1. a folder picked in Settings (saved in the state dir, survives restarts)
  2. Automatic: the configured folder ([media] root or --media) if it has a
     Movies or Photos folder, otherwise the first drive/folder found that has one
     (USB drives under /media, /run/media, /mnt), otherwise the configured folder
     (the "please plug in the movie drive" screen then waits for it).
No Qt in here.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from .library import PHOTO_EXTS, VIDEO_EXTS

log = logging.getLogger(__name__)

SEARCH_PARENTS = ["/media", "/run/media", "/mnt"]


def find_subdir(root: Path, name: str) -> Path | None:
    """root/name, any case; None if it isn't there."""
    try:
        if (root / name).is_dir():
            return root / name
        for child in root.iterdir():
            if child.is_dir() and child.name.lower() == name.lower():
                return child
    except OSError:
        pass
    return None


def has_media(root: Path, movies: str = "Movies", photos: str = "Photos") -> bool:
    return find_subdir(root, movies) is not None or find_subdir(root, photos) is not None


@dataclass
class MediaFolder:
    path: Path
    movies: int
    photos: int
    free_bytes: int
    total_bytes: int

    @property
    def label(self) -> str:
        return self.path.name or str(self.path)


def _count(folder: Path | None, exts: set[str], recursive: bool, limit: int = 50000) -> int:
    if folder is None:
        return 0
    n = 0
    try:
        it = folder.rglob("*") if recursive else folder.iterdir()
        for p in it:
            if p.suffix.lower() in exts and not p.name.startswith("."):
                n += 1
                if n >= limit:
                    break
    except OSError:
        pass
    return n


def describe(root: Path, movies: str = "Movies", photos: str = "Photos") -> MediaFolder:
    try:
        du = shutil.disk_usage(root)
        free, total = du.free, du.total
    except OSError:
        free = total = 0
    return MediaFolder(root,
                       _count(find_subdir(root, movies), VIDEO_EXTS, recursive=False),
                       _count(find_subdir(root, photos), PHOTO_EXTS, recursive=True),
                       free, total)


def candidate_roots(configured: Path, parents: list[str] | None = None) -> list[Path]:
    """Folders worth looking at, best first: the configured one, the usual dev
    folder, then every mounted drive (and one level below, for /media/<user>/<drive>)."""
    out: list[Path] = [configured, Path("~/vhs4all-media").expanduser(), Path("/media/vhs4all")]
    for parent in parents if parents is not None else SEARCH_PARENTS:
        p = Path(parent)
        try:
            kids = sorted(c for c in p.iterdir() if c.is_dir())
        except OSError:
            continue
        for k in kids:
            out.append(k)
            try:
                out += sorted(c for c in k.iterdir() if c.is_dir())
            except OSError:
                pass
    seen, uniq = set(), []
    for p in out:
        key = os.path.realpath(p)
        if key not in seen:
            seen.add(key)
            uniq.append(p)
    return uniq


def find_media_folders(configured: Path, movies: str = "Movies", photos: str = "Photos",
                       parents: list[str] | None = None) -> list[Path]:
    return [p for p in candidate_roots(configured, parents) if has_media(p, movies, photos)]


def auto_root(configured: Path, movies: str = "Movies", photos: str = "Photos",
              parents: list[str] | None = None) -> Path:
    found = find_media_folders(configured, movies, photos, parents)
    return found[0] if found else configured


class Prefs:
    """Choices made on the Settings screen, as a tiny JSON file in the state dir
    (the writable partition on the Pi). Atomic writes, power-cut safe."""

    def __init__(self, state_dir: Path):
        self.file = Path(state_dir) / "settings.json"
        try:
            self.data = json.loads(self.file.read_text(encoding="utf-8"))
            if not isinstance(self.data, dict):
                self.data = {}
        except FileNotFoundError:
            self.data = {}
        except (OSError, ValueError) as e:
            log.warning("Settings file unreadable, using defaults: %s", e)
            self.data = {}

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def set(self, key: str, value) -> None:
        if value is None:
            self.data.pop(key, None)
        else:
            self.data[key] = value
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.file)
