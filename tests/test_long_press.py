"""Slow, held or doubled presses through the real menu (Main.qml). Needs PySide6."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtQml", exc_type=ImportError)
from PySide6.QtCore import QEvent, QObject, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication, QKeyEvent  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402

from vhs4all import app as app_mod, config  # noqa: E402

OK, BACK, RIGHT = Qt.Key_Return, Qt.Key_Escape, Qt.Key_Right


@pytest.fixture
def menu(tmp_path, monkeypatch):
    qt = QGuiApplication.instance() or QGuiApplication([])
    (tmp_path / "Movies").mkdir()
    (tmp_path / "Movies" / "a.mp4").write_bytes(b"x")
    cfg = config.load(None)
    cfg.state_dir, cfg.media_root = tmp_path / "state", tmp_path
    b = app_mod.Backend(cfg)
    b.calls = []
    b.tv.switch_to_cable = lambda: b.calls.append("cable") or True
    b.tv.switch_to_pi = lambda: b.calls.append("box") or "done"
    b.player.play = lambda *a, **k: b.calls.append("movie")
    b.now = 1000.0
    monkeypatch.setattr(app_mod.time, "monotonic", lambda: b.now)
    engine = QQmlApplicationEngine()
    for k, v in (("backend", b), ("startFullscreen", False), ("uiScale", 1.0)):
        engine.rootContext().setContextProperty(k, v)
    engine.load(QUrl.fromLocalFile(str(app_mod.QML_DIR / "Main.qml")))
    win = engine.rootObjects()[0]
    target = win.findChild(QObject, "keyCatcher")

    def send(kind, key, held=False):
        qt.sendEvent(target, QKeyEvent(kind, key, Qt.NoModifier, "", held))

    def press(key, hold=0.1, then=1.0):
        """Hold a button for `hold` seconds (repeats like cage's: after 0.6 s, 25 a second)."""
        send(QEvent.KeyPress, key)
        t = 0.6
        start = b.now
        while t < hold:
            b.now = start + t
            send(QEvent.KeyPress, key, True)
            t += 0.04
        b.now = start + hold
        send(QEvent.KeyRelease, key)
        b.now += then
    b.press, b.screen = press, lambda: win.property("screen")
    b.tile = lambda: win.findChild(QObject, "home").property("current")
    yield b
    monkeypatch.undo()
    b.shutdown()
    win.close()
    del engine


def to_back_to_tv(menu):
    menu.press(RIGHT)
    menu.press(RIGHT)
    assert menu.tile() == 2


def test_long_ok_on_back_to_tv_stays_on_tv(menu):
    to_back_to_tv(menu)
    menu.press(OK, hold=3)
    assert menu.calls == ["cable"] and menu.screen() == "home"


def test_double_ok_on_back_to_tv_stays_on_tv(menu):
    to_back_to_tv(menu)
    menu.press(OK, then=0.15)
    menu.press(OK, then=1.0)
    menu.press(OK)
    assert menu.calls == ["cable"] and menu.screen() == "home"


def test_buttons_work_again_a_few_seconds_after_back_to_tv(menu):
    to_back_to_tv(menu)
    menu.press(OK, then=4)
    menu.press(OK)
    assert menu.screen() == "movies"


def test_long_ok_opens_one_thing(menu):
    menu.press(OK, hold=3)
    assert menu.screen() == "movies" and menu.calls == []
    menu.press(OK, then=0.2)
    menu.press(OK)
    assert menu.calls == ["movie"]


def test_long_back_goes_back_once(menu):
    menu.press(OK)
    menu.press(BACK, hold=2)
    assert menu.screen() == "home"


def test_held_arrow_moves_slowly(menu):
    menu.press(RIGHT, hold=0.5)
    assert menu.tile() == 1
    menu.press(Qt.Key_Left)
    menu.press(RIGHT, hold=0.85)
    assert menu.tile() == 2
