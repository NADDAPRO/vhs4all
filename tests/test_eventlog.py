import time

from vhs4all import eventlog
from vhs4all.cecwatch import Watch


def wait_for(cond, seconds=3):
    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    return cond()


def test_urgent_is_written_soon_and_then_at_most_once_a_minute(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "URGENT_AFTER", 0.05)
    e = eventlog.EventLog(tmp_path)
    e.add("quiet")
    time.sleep(0.15)
    assert not e.file.exists()                     # not worth a write by itself
    e.add("button", urgent=True)
    assert wait_for(e.file.exists)
    text = e.file.read_text()
    assert "quiet" in text and "button" in text and "up " in text
    e.add("button again", urgent=True)
    time.sleep(0.2)
    assert "again" not in e.file.read_text()       # held back in RAM ...
    assert "button again" in e.last("button")      # ... but known
    e.flush()
    assert "again" in e.file.read_text()


def test_size_is_capped(tmp_path):
    e = eventlog.EventLog(tmp_path, max_bytes=1000)
    for i in range(100):
        e.add(f"line {i} " + "x" * 50)
        e.flush()
    assert e.file.stat().st_size < 1200 and e.old.stat().st_size < 1200
    assert "line 99" in e.last("line")


def test_card_trouble_never_raises(tmp_path):
    (tmp_path / "file").write_text("")
    e = eventlog.EventLog(tmp_path / "file")       # a "folder" that can't be made
    e.add("x")
    e.flush()


def test_tv_standby_is_noted_but_changes_nothing():
    w = Watch("3.0.0.0")
    w.active = "3.0.0.0"
    assert w.feed("Received from TV to all (0 to 15): STANDBY (0x36)")
    assert w.standby and w.on_screen is True
    assert not w.feed("Received from Playback Device 1 to TV (4 to 0): STANDBY (0x36)")
