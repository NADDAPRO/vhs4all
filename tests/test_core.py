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


OGM_SAMPLE = """CHAPTER01=00:00:00.000
CHAPTER01NAME=June 2, 1990 Backyard picnic
CHAPTER02=00:01:09.000
CHAPTER02NAME=December 18, 1991  School holiday program
CHAPTER03=01:22:49.500
CHAPTER03NAME=Fishing trip, no date
"""


def test_ogm_and_dates(tmp_path):
    from vhs4all.chapters import load_sidecar, parse_ogm, split_date, to_ogm
    ch = parse_ogm(OGM_SAMPLE)
    assert [(c.start, c.date, c.title) for c in ch] == [
        (0, "Jun 2, 1990", "Backyard picnic"),
        (69, "Dec 18, 1991", "School holiday program"),
        (4969.5, "", "Fishing trip, no date"),
    ]
    assert ch[0].label == "Jun 2, 1990 – Backyard picnic"
    assert parse_ogm(to_ogm(ch)) == ch                      # round trip
    assert split_date("6/2/1990 Picnic")[:2] == ("Jun 2, 1990", 1990)
    assert split_date("1990-06-02: Picnic")[2] == "Picnic"
    assert split_date("Mayday parade 1990") == ("", None, "Mayday parade 1990")
    # Same name as the movie, .txt, is picked up
    (tmp_path / "Tape_09.mp4").write_bytes(b"x")
    (tmp_path / "Tape_09.txt").write_text(OGM_SAMPLE)
    assert len(load_sidecar(tmp_path / "Tape_09.mp4")) == 3
    # A same-named .txt that isn't a chapter list is ignored
    (tmp_path / "Tape_10.mp4").write_bytes(b"x")
    (tmp_path / "Tape_10.txt").write_text("notes about this tape")
    assert load_sidecar(tmp_path / "Tape_10.mp4") == []


def test_movies_and_home_movies_are_both_shown(tmp_path):
    from vhs4all.config import Config
    from vhs4all.library import scan_movie_folders
    from vhs4all.media import describe
    (tmp_path / "Home Movies").mkdir()
    (tmp_path / "Home Movies" / "1990 - Beach.mkv").write_bytes(b"x")
    cfg = Config(media_root=tmp_path)
    assert cfg.movies_dirs == [tmp_path / "Home Movies"]          # alias alone works
    assert [m.key for m in scan_movie_folders(cfg.movies_dirs)] == ["1990 - Beach.mkv"]
    (tmp_path / "Movies").mkdir()
    (tmp_path / "Movies" / "1985 - Wedding.mkv").write_bytes(b"x")
    (tmp_path / "Movies" / "1990 - Beach.mkv").write_bytes(b"x")   # same name in both
    movies = scan_movie_folders(cfg.movies_dirs)
    assert [m.key for m in movies] == ["1985 - Wedding.mkv", "1990 - Beach.mkv", "Home Movies/1990 - Beach.mkv"]
    assert describe(tmp_path).movies == 3


def test_chapter_file_names_people_actually_use(tmp_path):
    from vhs4all.chapters import load_sidecar
    v = tmp_path / "Tape02.mp4"
    v.write_bytes(b"x")
    (tmp_path / "Tape02Chapters.txt").write_bytes(
        b"CHAPTER01=00:00:00.000\r\nCHAPTER01NAME=May 22, 1998 Bath time\r\n"
        b"CHAPTER02=00:01:23.000\r\nCHAPTER02NAME=May 21, 1998 Circus\r\n")
    ch = load_sidecar(v)
    assert [c.start for c in ch] == [0, 83] and ch[1].title == "Circus"


def test_last_played(tmp_path):
    r = ResumeStore(tmp_path)
    assert r.last_played is None and r.last_position("a") is None
    r.save("a", 600, 7200)
    r = ResumeStore(tmp_path)                           # upgrade: taken from the resume points
    assert r.last_played == "a" and r.last_position("a") == 600
    r.set_played("b", 7199)
    r.save("b", 7199, 7200, finished=True)              # finishing a tape keeps the mark
    r = ResumeStore(tmp_path)
    assert r.last_played == "b" and r.last_position("b") == 7199
    assert r.last_position("a") == 600


def test_last_played_damaged_files(tmp_path):
    (tmp_path / "last-played.json").write_text("[1]")
    (tmp_path / "resume.json").write_text('{"a": 5}')
    assert ResumeStore(tmp_path).last_played is None
