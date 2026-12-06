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
