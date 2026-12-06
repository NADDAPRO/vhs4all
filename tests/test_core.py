import json
from pathlib import Path

from vhs4all.library import scan_movies, scan_photos, title_from_name
from vhs4all.resume import ResumeStore


def touch(p: Path):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")


def test_title_from_name():
    assert title_from_name("1987 - Christmas at Grandma's") == ("Christmas at Grandma's", 1987)
    assert title_from_name("1992_Lake House") == ("Lake House", 1992)
    assert title_from_name("Tape_03_FinalExport1080p") == ("Tape 03 FinalExport1080p", None)


def test_scan_movies_sorting_overrides_and_junk(tmp_path):
    m = tmp_path / "Movies"
    touch(m / "1992 - Lake.mp4")
    touch(m / "1987 - Xmas.mkv")
    touch(m / "Tape_03.mp4")
    touch(m / "._1992 - Lake.mp4")            # macOS junk
    touch(m / ".Trash-1000" / "old.mp4")
    touch(m / "notes.txt")
    touch(m / ".thumbs" / "Tape_03.jpg")
    (m / "library.json").write_text(json.dumps({"files": {"Tape_03.mp4": {"title": "Easter", "year": 1990}}}))
    movies = scan_movies(m)
    assert [x.title for x in movies] == ["Xmas", "Easter", "Lake"]
    assert movies[1].thumb == m / ".thumbs" / "Tape_03.jpg"
    assert movies[1].key == "Tape_03.mp4"


def test_scan_missing_dirs(tmp_path):
    assert scan_movies(tmp_path / "nope") == []
    assert scan_photos(tmp_path / "nope") == []


def test_photos(tmp_path):
    touch(tmp_path / "a" / "1.JPG")
    touch(tmp_path / "b.png")
    touch(tmp_path / "c.heic")
    assert len(scan_photos(tmp_path)) == 2


def test_resume_rules(tmp_path):
    r = ResumeStore(tmp_path)
    r.save("a", 30, 7200)                 # first minute: not remembered
    assert r.get("a") == 0
    r.save("a", 1800, 7200)
    assert r.get("a") == 1795             # rewinds 5 s
    r.save("a", 20, 7200)                 # backed out early after "Start over": keep old point
    assert r.get("a") == 1795
    r = ResumeStore(tmp_path)             # survives restart
    assert r.get("a") == 1795
    r.save("a", 7150, 7200)               # in the last 90 s: finished
    assert r.get("a") == 0
    r.save("b", 600, 7200)
    r.save("b", 650, 7200, finished=True)
    assert r.get("b") == 0


def test_resume_corrupt_file(tmp_path):
    (tmp_path / "resume.json").write_text("{not json")
    assert ResumeStore(tmp_path).get("x") == 0


def test_media_subdirs_case_insensitive(tmp_path):
    from vhs4all.config import Config
    (tmp_path / "movies").mkdir()
    cfg = Config(media_root=tmp_path)
    assert cfg.movies_dir == tmp_path / "movies"
    assert cfg.photos_dir == tmp_path / "Photos"     # missing: falls back to the default name


def test_parse_time_formats():
    import datetime as d
    from vhs4all.chapters import parse_time
    assert parse_time("1:02:03") == 3723
    assert parse_time("62:03") == 3723
    assert parse_time("0:00:05.5") == 5.5
    assert parse_time(d.time(1, 2, 3)) == 3723
    assert parse_time(d.timedelta(hours=2)) == 7200
    assert abs(parse_time(0.0434027778) - 3750) < 0.01      # Excel day fraction
    assert parse_time("Christmas") is None
    assert parse_time("1:75:00") is None


def test_chapters_sidecar_roundtrip(tmp_path):
    from vhs4all.chapters import Chapter, chapter_at, load_sidecar, write_sidecar
    from vhs4all.library import scan_movies
    m = tmp_path / "Movies"
    touch(m / "Tape_03.mp4")
    write_sidecar(m / "Tape_03.mp4", [Chapter(872, "Birthday"), Chapter(0, "Christmas"), Chapter(872, "dup")])
    ch = load_sidecar(m / "Tape_03.mp4")
    assert [(c.start, c.title) for c in ch] == [(0, "Christmas"), (872, "dup")]
    assert scan_movies(m)[0].chapters == ch          # sidecar isn't listed as a movie
    assert len(scan_movies(m)) == 1
    assert chapter_at(ch, 10) == 0 and chapter_at(ch, 900) == 1
