"""Chapters ("events") inside a tape.

Convention: a text file with the SAME NAME as the movie, in the same folder.

    Tape_03_FinalExport1080p.mp4
    Tape_03_FinalExport1080p.txt        <- events for that tape

The .txt uses the common "OGM" chapter format (what MKVToolNix and many editors
read/write):

    CHAPTER01=00:00:00.000
    CHAPTER01NAME=June 22, 1999 Birthday party
    CHAPTER02=00:01:09.000
    CHAPTER02NAME=June 22, 1999 Spring concert

A date at the start of a name ("June 22, 1999", "6/22/1999", "1999-06-22") is shown
beside the event. Also read: "<movie>.chapters.txt", "<movie>.chapters.csv"
(start,title) and "chapters" in Movies/library.json. tools/import_chapters.py turns
a spreadsheet log into the .txt.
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


_MONTHS = ("january february march april may june july august september october "
           "november december").split()
_MON = {m[:3]: i + 1 for i, m in enumerate(_MONTHS)}
_DATE_PATTERNS = [
    # "June 22, 1999 ..." / "Jun 22 1999 ..." / "Sept. 3, 2000 ..."
    (re.compile(r"^\s*([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+((?:19|20)\d\d)\b[\s,:;-]*(.*)$"), "mdy_name"),
    # "6/22/1999 ..." / "06-22-1999 ..."
    (re.compile(r"^\s*(\d{1,2})[/.-](\d{1,2})[/.-]((?:19|20)\d\d)\b[\s,:;-]*(.*)$"), "mdy_num"),
    # "1999-06-22 ..."
    (re.compile(r"^\s*((?:19|20)\d\d)-(\d{1,2})-(\d{1,2})\b[\s,:;-]*(.*)$"), "ymd"),
]


@dataclass(frozen=True)
class Chapter:
    start: float
    title: str
    date: str = ""          # display form, e.g. "Jun 22, 1999" ("" if the name has no date)
    year: int | None = None

    @property
    def label(self) -> str:
        """What the event is called on screen during playback."""
        return f"{self.date} \u2013 {self.title}" if self.date else self.title


def split_date(name: str) -> tuple[str, int | None, str]:
    """'June 22, 1999 Birthday' -> ('Jun 22, 1999', 1999, 'Birthday')."""
    name = " ".join(name.split())
    for rx, kind in _DATE_PATTERNS:
        m = rx.match(name)
        if not m:
            continue
        a, b, c, rest = m.groups()
        try:
            if kind == "mdy_name":
                mon = _MON.get(a[:3].lower())
                if not mon:
                    continue
                d = _dt.date(int(c), mon, int(b))
            elif kind == "mdy_num":
                d = _dt.date(int(c), int(a), int(b))
            else:
                d = _dt.date(int(a), int(b), int(c))
        except ValueError:
            continue
        date = f"{_MONTHS[d.month - 1][:3].title()} {d.day}, {d.year}"
        return date, d.year, (rest.strip() or date)
    return "", None, name


def make_chapter(start: float, name: str) -> Chapter:
    date, year, title = split_date(name)
    return Chapter(start, title, date, year)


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
    """Where the importer writes a tape's events: same name as the movie, .txt."""
    return video.with_suffix(".txt")


def _clean(chapters: list[Chapter]) -> list[Chapter]:
    return sorted({c.start: c for c in chapters if c.start >= 0 and c.title}.values(), key=lambda c: c.start)


_OGM = re.compile(r"^\s*CHAPTER(\d+)(NAME)?\s*=\s*(.*?)\s*$", re.I)


def parse_ogm(text: str) -> list[Chapter]:
    times: dict[str, float] = {}
    names: dict[str, str] = {}
    for line in text.splitlines():
        m = _OGM.match(line)
        if not m:
            continue
        num, is_name, value = m.groups()
        num = num.lstrip("0") or "0"
        if is_name:
            names[num] = value
        else:
            t = parse_time(value)
            if t is not None:
                times[num] = t
    return _clean([make_chapter(t, names.get(n, f"Part {n}")) for n, t in times.items()])


def parse_csv(text: str) -> list[Chapter]:
    out = []
    for row in csv.DictReader(text.splitlines()):
        t = parse_time(row.get("start"))
        title = (row.get("title") or "").strip()
        if t is not None and title:
            out.append(make_chapter(t, title))
    return _clean(out)


def sidecar_candidates(video: Path) -> list[Path]:
    """Chapter files for a video, best match first, any capitalization:
    Tape03.txt, Tape03Chapters.txt, "Tape03 Chapters.txt", Tape03_chapters.txt,
    Tape03-chapters.txt, Tape03.chapters.txt (and .csv for each)."""
    stem = video.stem.lower()
    wanted = [stem] + [stem + sep + "chapters" for sep in ("", " ", "_", "-", ".")]
    try:
        files = {f.name.lower(): f for f in video.parent.iterdir() if f.is_file()}
    except OSError:
        return []
    out = []
    for ext in (".txt", ".csv"):
        for w in wanted:
            f = files.get(w + ext)
            if f is not None and f.suffix.lower() == ext and f != video:
                out.append(f)
    return out


def load_sidecar(video: Path) -> list[Chapter]:
    """Events for a movie from the first chapter file found next to it."""
    for f in sidecar_candidates(video):
        try:
            text = f.read_text(encoding="utf-8-sig", errors="replace")
        except OSError as e:
            log.warning("Can't read %s: %s", f, e)
            continue
        chapters = parse_ogm(text) if _OGM.search(text) or "CHAPTER" in text.upper() else []
        if not chapters and f.suffix.lower() == ".csv":
            try:
                chapters = parse_csv(text)
            except csv.Error as e:
                log.warning("Bad chapters file %s: %s", f, e)
        if chapters:
            return chapters
    return []


def from_json(items) -> list[Chapter]:
    out = []
    for it in items or []:
        t = parse_time(it.get("start"))
        if t is not None and it.get("title"):
            out.append(make_chapter(t, str(it["title"])))
    return _clean(out)


def to_ogm(chapters: list[Chapter]) -> str:
    lines = []
    for i, c in enumerate(_clean(chapters), 1):
        s = c.start
        stamp = f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{s % 60:06.3f}"
        name = f"{_long_date(c)} {c.title}" if c.date else c.title
        lines += [f"CHAPTER{i:02d}={stamp}", f"CHAPTER{i:02d}NAME={name}"]
    return "\n".join(lines) + "\n"


def _long_date(c: Chapter) -> str:
    mon, rest = c.date.split(" ", 1)
    full = next(m for m in _MONTHS if m.startswith(mon.lower()))
    return f"{full.title()} {rest}"


def write_sidecar(video: Path, chapters: list[Chapter]) -> Path:
    f = sidecar_path(video)
    f.write_text(to_ogm(chapters), encoding="utf-8")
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
