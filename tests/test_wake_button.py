"""The "Go to Home Movies" button through the real Backend. Needs PySide6."""
import time

import pytest

pytest.importorskip("PySide6.QtGui", exc_type=ImportError)
from PySide6.QtCore import QCoreApplication  # noqa: E402

from vhs4all import app as app_mod, cecwatch, config  # noqa: E402

BUTTON = 0x800f040d          # the default wake button


@pytest.fixture
def box(tmp_path, monkeypatch):
    qt = QCoreApplication.instance() or QCoreApplication([])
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


def test_restarts_only_when_the_address_is_gone_and_nothing_plays(box):
    box.press(True)
    assert box.restarts == []
    box.tv.address_lost = True
    box._playing = object()
    box.press(True)
    assert box.restarts == []
    box._playing = None
    box.press(True)
    assert box.restarts == [1]


def test_no_restart_loop_after_power_on(box):
    box.tv.address_lost = True
    box.RESTART_MIN_UPTIME = 99999
    box.press(True)
    assert box.restarts == []


def test_app_restart_leaves_the_tv_alone(box, monkeypatch):
    calls = []
    box.bring_up = calls.append
    box.tv.is_mock = False
    box.started()
    assert calls == []
    monkeypatch.setattr(app_mod, "uptime", lambda: 40.0)
    box.started()
    assert calls == ["power-on"]
    box.tv.is_mock = True
