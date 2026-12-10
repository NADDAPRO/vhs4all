import random

from vhs4all.diagnostics import drive_check, status_rows


def test_drive_missing_ok_and_unreadable(tmp_path):
    movies = tmp_path / "Movies"
    assert drive_check([movies]) == "missing"
    movies.mkdir()
    assert drive_check([movies]) == "ok"                      # empty but readable
    (movies / "tape.mkv").write_bytes(b"x" * 200_000)
    assert drive_check([movies], random.Random(1)) == "ok"
    (movies / "tape.mkv").unlink()
    (movies / "tape.mkv").mkdir()                             # "file" that can't be read
    assert drive_check([movies]) == "error"


def test_rows_read_out_loud():
    rows = status_rows({"wifi": True, "internet": False, "drive": "stuck", "remote": None})
    assert [(r["label"], r["text"], r["state"]) for r in rows] == [
        ("Wi-Fi", "OK", "ok"), ("Internet", "No", "bad"), ("Movie drive", "Not responding", "bad")]


def test_remote_help_only_once_tailscale_exists():
    rows = status_rows({"wifi": None, "internet": None, "drive": None, "remote": True})
    assert rows[-1]["label"] == "Outside access" and rows[0]["text"] == "…"
