"""Chapters ("events") inside a tape.

Each tape can have a sidecar file next to it:  "<movie name>.chapters.csv"

    start,title
    0:00:00,Christmas morning 1987
    0:14:32,Grandpa's 80th birthday
    1:02:10,Lake house - fishing

Make it from a tape log spreadsheet with tools/import_chapters.py.
Chapters can also be listed in Movies/library.json as
{"files": {"Tape_03.mp4": {"chapters": [{"start": "0:14:32", "title": "..."}]}}}.
"""
from __future__ import annotations

import csv
import datetime as _dt
import logging
import re
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

_HMS = re.compile(r"^\s*(?:(\d+):)?(\d{1,2}):(\d{1,2})(?:[.,](\d+))?\s*$")


@dataclass(frozen=True)
class Chapter:
    start: float
    title: str


def parse_time(value) -> float | None:
    """Seconds from '1:02:03', '62:03', '1:02:03.5', a plain number of seconds,
    or the time/timedelta/float values a spreadsheet hands back. None if not a time."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, _dt.timedelta):
        return value.total_seconds()
    if isinstance(value, _dt.time):
        return value.hour * 3600 + value.minute * 60 + value.second + value.microsecond / 1e6
    if isinstance(value, _dt.datetime):
        return None
    if isinstance(value, (int, float)):
        # Excel stores times as a fraction of a day (0.0434 = 1:02:30).
        return float(value) * 86400 if 0 <= value < 1 else float(value)
    s = str(value).strip()
    if not s:
        return None
    m = _HMS.match(s)
    if m:
        h, mi, se, frac = m.groups()
        if int(se) >= 60 or (h is not None and int(mi) >= 60):
            return None
        return int(h or 0) * 3600 + int(mi) * 60 + int(se) + (float("0." + frac) if frac else 0.0)
    try:
        return float(s)
    except ValueError:
        return None


def fmt_time(seconds: float) -> str:
    s = int(seconds)
    h, m = divmod(s // 60, 60)
    return f"{h}:{m:02d}:{s % 60:02d}" if h else f"{m}:{s % 60:02d}"


def sidecar_path(video: Path) -> Path:
    return video.with_name(video.stem + ".chapters.csv")


def _clean(chapters: list[Chapter]) -> list[Chapter]:
    out = sorted({c.start: c for c in chapters if c.start >= 0 and c.title}.values(), key=lambda c: c.start)
    return out


def load_sidecar(video: Path) -> list[Chapter]:
    f = sidecar_path(video)
    if not f.is_file():
        return []
    chapters = []
    try:
        with open(f, newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                t = parse_time(row.get("start"))
                title = (row.get("title") or "").strip()
                if t is not None and title:
                    chapters.append(Chapter(t, title))
    except (OSError, csv.Error) as e:
        log.warning("Bad chapters file %s: %s", f, e)
        return []
    return _clean(chapters)


def from_json(items) -> list[Chapter]:
    out = []
    for it in items or []:
        t = parse_time(it.get("start"))
        if t is not None and it.get("title"):
            out.append(Chapter(t, str(it["title"]).strip()))
    return _clean(out)


def write_sidecar(video: Path, chapters: list[Chapter]) -> Path:
    f = sidecar_path(video)
    with open(f, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["start", "title"])
        for c in _clean(chapters):
            w.writerow([fmt_time(c.start), c.title])
    return f


def chapter_at(chapters: list[Chapter], pos: float) -> int:
    """Index of the chapter playing at pos, or -1 before the first one."""
    idx = -1
    for i, c in enumerate(chapters):
        if c.start <= pos + 0.5:
            idx = i
        else:
            break
    return idx
