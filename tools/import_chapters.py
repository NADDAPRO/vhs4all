#!/usr/bin/env python3
"""Turn a tape's log (Excel .xlsx, .csv, or an OGM chapters .txt) into the events
file the player reads: a .txt with the same name as the movie, next to it.
(If you already have an OGM .txt like CHAPTER01=... you can also just rename it.)

    python tools/import_chapters.py "Tape 03 log.xlsx" "E:\\Movies\\Tape_03_FinalExport1080p.mp4" --dry-run
    python tools/import_chapters.py "Tape 03 log.xlsx" "E:\\Movies\\Tape_03_FinalExport1080p.mp4"

It guesses which column holds the time and which the description (from header names
like Time/Start/Timestamp and Description/Event/Title, or from the contents). Check the
--dry-run output, then override if needed:
    --time-col "Start"  --title-col "Description"   (header name or column number, 1 = A)
    --prefix-col "Date"     put another column in front of the title ("6/12/1987 - ...")
    --offset -12            shift every time (seconds) if the export starts later/earlier than the log
    --sheet "Tape 3"        which worksheet (default: the first)
Excel needs:  pip install openpyxl
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vhs4all.chapters import fmt_time, make_chapter, parse_ogm, parse_time, sidecar_path, write_sidecar  # noqa: E402

TIME_WORDS = ("start", "time", "timestamp", "begin", "timecode", "tc", "in", "counter", "position")
TITLE_WORDS = ("description", "desc", "event", "title", "subject", "contents", "content", "notes", "note", "what")


def read_rows(path: Path, sheet: str | None) -> list[list]:
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        try:
            import openpyxl
        except ImportError:
            sys.exit("Reading Excel needs openpyxl:  pip install openpyxl   (or save the sheet as CSV)")
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb[sheet] if sheet else wb.worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True)]
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [row for row in csv.reader(text.splitlines(), dialect)]


def is_time(v) -> bool:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return 0 <= v < 1          # bare numbers only count if they look like Excel times
    return parse_time(v) is not None and ":" in str(v)


def find_header(rows) -> int | None:
    for i, row in enumerate(rows[:15]):
        cells = [str(c).strip().lower() for c in row if c is not None and str(c).strip()]
        if any(c in TIME_WORDS + TITLE_WORDS or any(c.startswith(w) for w in TIME_WORDS + TITLE_WORDS)
               for c in cells) and not any(is_time(c) for c in row):
            return i
    return None


def pick(header, wanted: str | None, words, data, test) -> int | None:
    if wanted:
        if wanted.isdigit():
            return int(wanted) - 1
        for i, h in enumerate(header or []):
            if h is not None and str(h).strip().lower() == wanted.lower():
                return i
        sys.exit(f"No column named {wanted!r}. Columns: {header}")
    if header:
        for w in words:                         # keyword order = priority
            for i, h in enumerate(header):
                if h is not None and str(h).strip().lower().startswith(w):
                    return i
    width = max((len(r) for r in data), default=0)
    scores = [sum(1 for r in data if i < len(r) and test(r[i])) for i in range(width)]
    best = max(range(width), key=lambda i: scores[i], default=None)
    return best if best is not None and scores[best] else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log", type=Path, help="tape log (.xlsx or .csv)")
    ap.add_argument("movie", type=Path, help="the movie file the log belongs to")
    ap.add_argument("--time-col"); ap.add_argument("--title-col"); ap.add_argument("--prefix-col")
    ap.add_argument("--sheet"); ap.add_argument("--offset", type=float, default=0.0)
    ap.add_argument("--dry-run", action="store_true", help="show what would be written")
    a = ap.parse_args()

    if a.log.suffix.lower() == ".txt":
        chapters = parse_ogm(a.log.read_text(encoding="utf-8-sig", errors="replace"))
        if not chapters:
            sys.exit("No CHAPTERxx= lines found in that .txt")
        return finish(chapters, 0, a)

    rows = [r for r in read_rows(a.log, a.sheet) if any(c not in (None, "") for c in r)]
    h = find_header(rows)
    header = rows[h] if h is not None else None
    data = rows[h + 1:] if h is not None else rows

    tcol = pick(header, a.time_col, TIME_WORDS, data, is_time)
    if tcol is None:
        sys.exit("Couldn't find a time column; use --time-col")
    def texty(v):
        return isinstance(v, str) and not is_time(v) and len(v.strip()) > 2
    dcol = pick(header, a.title_col, TITLE_WORDS, [[None if i == tcol else c for i, c in enumerate(r)] for r in data], texty)
    if dcol is None:
        sys.exit("Couldn't find a description column; use --title-col")
    pcol = pick(header, a.prefix_col, (), data, lambda v: False) if a.prefix_col else None

    name = lambda i: (str(header[i]) if header and i < len(header) else f"column {i + 1}")
    print(f"Time from: {name(tcol)}   Title from: {name(dcol)}" + (f"   Prefix: {name(pcol)}" if pcol is not None else ""))

    chapters, skipped = [], 0
    for r in data:
        t = parse_time(r[tcol]) if tcol < len(r) else None
        title = str(r[dcol]).strip() if dcol < len(r) and r[dcol] is not None else ""
        if pcol is not None and pcol < len(r) and r[pcol] not in (None, ""):
            p = r[pcol]
            p = p.strftime("%-m/%-d/%Y") if hasattr(p, "strftime") and sys.platform != "win32" else (
                p.strftime("%#m/%#d/%Y") if hasattr(p, "strftime") else str(p).strip())
            title = f"{p} - {title}" if title else p
        if t is None or not title:
            skipped += 1
            continue
        chapters.append(make_chapter(max(0.0, t + a.offset), title))
    return finish(chapters, skipped, a)


def finish(chapters, skipped, a) -> int:
    for c in chapters:
        print(f"  {fmt_time(c.start):>8}  {c.date:>13}  {c.title}")
    print(f"{len(chapters)} events, {skipped} rows skipped (no time or no title)")
    if not chapters:
        return 1
    if a.dry_run:
        print(f"(dry run) would write {sidecar_path(a.movie)}")
    else:
        print(f"Wrote {write_sidecar(a.movie, chapters)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
