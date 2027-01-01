"""The "Go to Home Movies" button through the real Backend. Needs PySide6."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6.QtGui", exc_type=ImportError)
from PySide6.QtGui import QGuiApplication  # noqa: E402

from vhs4all import app as app_mod, cecwatch, config  # noqa: E402

BUTTON = 0x800f040d          # the default wake button


@pytest.fixture
def box(tmp_path, monkeypatch):
    qt = QGuiApplication.instance() or QGuiApplication([])
    cfg = config.load(None)
    cfg.state_dir = cfg.media_root = tmp_path
    b = app_mod.Backend(cfg)
    b.sent = []
    b.restarts = []
    b.tv.switch_to_pi = lambda: b.sent.append(1) or "done"
    b.restartDevice = lambda: b.restarts.append(1) or {"ok": True}
    monkeypatch.setattr(app_mod, "uptime", lambda: 9999.0)

    def press(on_screen):
        monkeypatch.setattr(cecwatch, "read_state",
                            lambda *a: {"on_screen": on_screen, "active": "1.0.0.0", "time": time.time()})
        b._check_screen()
        before = len(b.sent)
        b._remote_pressed("ir", BUTTON)
        end = time.monotonic() + 2
        while len(b.sent) == before and time.monotonic() < end:
            time.sleep(0.01)
        time.sleep(0.05)
        qt.processEvents()
        return len(b.sent) - before
    b.press = press
    yield b
    b.shutdown()


@pytest.mark.parametrize("on_screen", [False, None, True])
def test_always_asks_the_tv(box, on_screen):
    """True is the case that failed in the field: the TV had been off, came back on the cable
    box without saying so, and the box still believed it was the one on screen."""
    assert box.press(on_screen) == 1
    assert box.press(on_screen) == 1          # and again


def test_every_press_and_its_result_are_recorded(box):
    box.press(True)
    assert "result: done" in box.events.last("Home Movies button")


def test_a_missed_first_press_does_not_block_the_next(box, monkeypatch):
    """TV off on the cable input: the box knows it isn't showing, the first press goes out but
    the TV misses it and says nothing. The next press must still go out."""
    st = {"on_screen": False, "active": "1.0.0.0", "time": time.time()}
    box.press(False)
    monkeypatch.setattr(cecwatch, "read_state", lambda *a: st)
    box._check_screen()
    before = len(box.sent)
    box._remote_pressed("ir", BUTTON)
    time.sleep(0.1)
    assert len(box.sent) == before + 1


def test_restarts_once_only_and_not_during_a_movie(box):
    box.press(True)
    assert box.restarts == []
    box.tv.address_lost = True
    box._playing = object()
    box.press(True)
    assert box.restarts == []
    box._playing = None
    box.press(True)
    box.press(True)
    assert box.restarts == [1]
    box.prefs = app_mod.Prefs(box.cfg.state_dir)        # as after the restart
    box.press(True)
    assert box.restarts == [1]
    box.tv.address_lost, box.tv.announced_ok = False, True      # it works again ...
    box.press(True)
    box.tv.address_lost, box.tv.announced_ok = True, False      # ... so a new loss may restart
    box.press(True)
    assert box.restarts == [1, 1]


def test_nothing_restarts_without_the_button(box):
    box.tv.address_lost = True
    for why in ("power-on", "a button after Back to TV"):
        box._brought_up(why, "GAVE UP")
    assert box.restarts == []


def test_only_the_first_start_after_power_on_takes_the_tv(box, monkeypatch, tmp_path):
    monkeypatch.setattr(app_mod, "BOOT_MARK", tmp_path / "mark")
    calls = []
    box.bring_up = calls.append
    box.tv.is_mock = False
    box.started()                                       # up for hours: an app restart
    assert calls == []
    (tmp_path / "mark").unlink()
    monkeypatch.setattr(app_mod, "uptime", lambda: 40.0)
    box.started()
    box.started()                                       # crashed right after power-on
    assert calls == ["power-on"]
    box.tv.is_mock = True
