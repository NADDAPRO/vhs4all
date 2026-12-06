#!/usr/bin/env python3
"""Make menu thumbnails for every movie, on the PC (Windows/Linux/macOS), so the
Pi never has to. Needs ffmpeg and ffprobe on the PATH.

    python make_thumbnails.py "E:\\Movies"            # frame at 10% of each movie
    python make_thumbnails.py "E:\\Movies" --force    # redo existing ones

Writes Movies/.thumbs/<movie name>.jpg (480 px wide). To pick a better frame for
one tape, set "thumb_at": seconds for it in library.json and re-run with --force.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

VIDEO_EXTS = {".mp4", ".m4v", ".mkv", ".mov", ".avi", ".mpg", ".mpeg", ".ts",
              ".m2ts", ".mts", ".webm", ".wmv", ".vob", ".flv", ".3gp", ".dv"}


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("movies_dir", type=Path)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    lib = {}
    lj = args.movies_dir / "library.json"
    if lj.is_file():
        lib = json.loads(lj.read_text(encoding="utf-8")).get("files", {})
    for v in sorted(args.movies_dir.rglob("*")):
        if v.suffix.lower() not in VIDEO_EXTS or any(p.startswith(".") for p in v.relative_to(args.movies_dir).parts):
            continue
        out = v.parent / ".thumbs" / (v.stem + ".jpg")
        if out.exists() and not args.force:
            continue
        out.parent.mkdir(exist_ok=True)
        key = v.relative_to(args.movies_dir).as_posix()
        at = (lib.get(key) or lib.get(v.name) or {}).get("thumb_at") or duration(v) * 0.10
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.1f}", "-i", str(v),
                            "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "3", str(out)])
        print(("OK   " if r.returncode == 0 else "FAIL ") + key)
    return 0


if __name__ == "__main__":
    sys.exit(main())
