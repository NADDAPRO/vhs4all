"""Find movies and photos on the content drive. No Qt in here (UI-agnostic).

Titles come from, in order:
  1. Movies/library.json  {"files": {"Tape_03.mp4": {"title": "Christmas", "year": 1987}}}
  2. The file name, "1987 - Christmas at Grandma's.mp4" -> year 1987, title "Christmas at Grandma's"
  3. The file name with _ and . turned into spaces.

Thumbnails (optional, make them on the PC with tools/make_thumbnails.py):
  "<name>.jpg" next to the movie, or ".thumbs/<name>.jpg" in the same folder.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from .chapters import Chapter, from_json, load_sidecar

log = logging.getLogger(__name__)

VIDEO_EXTS = {".mp4", ".m4v", ".mkv", ".mov", ".avi", ".mpg", ".mpeg", ".ts",
              ".m2ts", ".mts", ".webm", ".wmv", ".vob", ".flv", ".3gp", ".dv"}
PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
THUMB_EXTS = (".jpg", ".jpeg", ".png")
_YEAR_TITLE = re.compile(r"^\s*((?:19|20)\d\d)\s*[-_.]+\s*(.+?)\s*$")


@dataclass
class Movie:
    path: Path
    key: str            # path relative to the movies folder; used for resume
    title: str
    year: int | None
    thumb: Path | None
    chapters: list[Chapter] = field(default_factory=list)


def _visible_files(root: Path):
    """All files under root, skipping hidden/system junk (.Trash, ._foo, $RECYCLE.BIN...)."""
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).parts
        if any(part.startswith((".", "$")) or part == "System Volume Information" for part in rel):
            continue
        if p.is_file():
            yield p


def title_from_name(stem: str) -> tuple[str, int | None]:
    m = _YEAR_TITLE.match(stem)
    if m:
        return m.group(2).strip(), int(m.group(1))
    return re.sub(r"[_.]+", " ", stem).strip(), None


def _load_overrides(movies_dir: Path) -> dict:
    f = movies_dir / "library.json"
    if not f.is_file():
        return {}
    try:
        return json.loads(f.read_text(encoding="utf-8")).get("files", {})
    except (OSError, ValueError) as e:
        log.warning("Ignoring bad %s: %s", f, e)
        return {}


def _find_thumb(video: Path, override: str | None) -> Path | None:
    if override:
        p = video.parent / override
        return p if p.is_file() else None
    for d in (video.parent, video.parent / ".thumbs"):
        for ext in THUMB_EXTS:
            p = d / (video.stem + ext)
            if p.is_file():
                return p
    return None


def scan_movies(movies_dir: Path) -> list[Movie]:
    if not movies_dir.is_dir():
        return []
    overrides = _load_overrides(movies_dir)
    movies = []
    for p in _visible_files(movies_dir):
        if p.suffix.lower() not in VIDEO_EXTS:
            continue
        key = p.relative_to(movies_dir).as_posix()
        o = overrides.get(key) or overrides.get(p.name) or {}
        title, year = title_from_name(p.stem)
        movies.append(Movie(
            path=p, key=key,
            title=o.get("title", title),
            year=o.get("year", year),
            thumb=_find_thumb(p, o.get("thumb")),
            chapters=from_json(o.get("chapters")) or load_sidecar(p),
        ))
    movies.sort(key=lambda m: (m.year is None, m.year or 0, m.title.lower()))
    return movies


def scan_movie_folders(folders: list[Path]) -> list[Movie]:
    """Movies from several folders as one list. The first folder's resume keys stay
    as they were; the others' are prefixed with their folder name, so two tapes with
    the same file name never share a resume point."""
    movies = []
    for i, folder in enumerate(folders):
        for m in scan_movies(folder):
            if i:
                m.key = f"{folder.name}/{m.key}"
            movies.append(m)
    movies.sort(key=lambda m: (m.year is None, m.year or 0, m.title.lower()))
    return movies


def scan_photos(photos_dir: Path) -> list[Path]:
    if not photos_dir.is_dir():
        return []
    return [p for p in _visible_files(photos_dir) if p.suffix.lower() in PHOTO_EXTS]
