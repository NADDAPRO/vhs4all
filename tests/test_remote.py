import random
from pathlib import Path

from vhs4all import remote as r
from vhs4all.media import Prefs

REPO = Path(__file__).resolve().parent.parent
KEYMAPS = [REPO / "deploy" / "rc_keymaps"]


def test_keymap_files_parse():
    cec = r.load_keymap(r.keymap_path("cec", KEYMAPS))
    ir = r.load_keymap(r.keymap_path("ir", KEYMAPS))
    # Today's known-good TV remote: arrows, OK=Enter, Back=Esc
    assert cec[0x01] == 103 and cec[0x02] == 108 and cec[0x03] == 105 and cec[0x04] == 106
    assert cec[0x00] == 28 and cec[0x0d] == 1
    # Windows MCE remote out of the box
    assert ir[0x800f041e] == 103 and ir[0x800f0422] == 28 and ir[0x800f0423] == 1
    assert set(r.ACTION_KEY.values()) <= set(ir.values()) and set(r.ACTION_KEY.values()) <= set(cec.values())


def test_standard_is_the_keymap_file():
    base = {0x01: 103, 0x02: 108, 0x44: 164}
    assert r.wanted_table("cec", base, {}) == base
    assert r.plan_changes(dict(base), r.wanted_table("cec", base, {})) == {}


def mapping(kind="ir", start=0x10):
    return {a: r.Button(kind, start + i) for i, a in enumerate(r.ACTIONS)}


def test_taught_buttons_on_top_and_cleanup():
    base = {0x01: 103, 0x02: 108, 0x44: 164}
    m = mapping("cec", 0x20)
    want = r.wanted_table("cec", base, m)
    assert want[0x20] == 103 and want[0x25] == 1 and want[0x01] == 103 and want[0x44] == 164
    assert r.wanted_table("ir", base, m) == base         # IR buttons don't touch the CEC remote
    # Left over from a test that was cut short: an action key on a button that isn't
    # in the file any more is removed; non-action keys (numbers, volume) are left alone.
    current = {**base, 0x99: 105, 0x98: 115}
    assert r.plan_changes(current, base) == {0x99: 0}


def test_mapping_json_roundtrip_and_refusals():
    m = mapping()
    assert r.mapping_from_json(r.mapping_to_json(m)) == m
    assert r.mapping_to_json({}) is None
    bad = r.mapping_to_json(m)
    bad["down"] = bad["up"]                    # one button for two things
    assert r.mapping_from_json(bad) == {}
    assert r.mapping_from_json({"up": {"kind": "ir", "scancode": "0x1"}}) == {}
    assert r.mapping_from_json("junk") == {}
    assert r.mapping_from_json(None) == {}


class Box:
    def __init__(self):
        self.applied = []
        self.saved = None

    def apply(self, m):
        self.applied.append(dict(m))
        return True

    def save(self, m):
        self.saved = dict(m)


def teach_all(ln, now=0.0):
    for i, _ in enumerate(r.ACTIONS):
        ln.press("ir", 0x100 + i, now)


def test_learn_refuses_a_button_already_taken():
    box = Box()
    ln = r.Learner(old={}, apply=box.apply, save=box.save, rng=random.Random(1))
    ln.start(-5)
    ln.press("ir", 0x100, 1)
    assert ln.action == "down"
    ln.press("ir", 0x100, 2)
    assert ln.action == "down" and "already UP" in ln.note
    ln.press("cec", 0x100, 3)                  # same code, other receiver: a different button
    assert ln.action == "left"


def test_learn_then_pass_test_keeps():
    box = Box()
    ln = r.Learner(old={}, apply=box.apply, save=box.save, rng=random.Random(2))
    ln.start(-5)
    teach_all(ln)
    assert ln.phase == "test" and sorted(ln.order) == sorted(r.TEST_ACTIONS)
    assert box.applied == [ln.taught]           # new buttons switched on for the test
    ln.press("ir", 0xdead, 1)
    assert "isn't one of the new" in ln.note
    for i, a in enumerate(ln.order):
        wrong = [x for x in r.TEST_ACTIONS if x != a][0]
        ln.press("ir", ln.taught[wrong].scancode, 1 + i)   # wrong one first: no harm
        assert ln.phase == "test"
        ln.press("ir", ln.taught[a].scancode, 1 + i)
    assert ln.phase == "kept" and box.saved == ln.taught
    assert len(box.applied) == 1


def test_test_times_out_and_reverts():
    box = Box()
    old = mapping("cec", 0x40)
    ln = r.Learner(old=old, apply=box.apply, save=box.save)
    ln.start(-5)
    teach_all(ln, 0)
    ln.press("ir", ln.taught[ln.order[0]].scancode, 10)    # a correct press restarts the clock
    ln.tick(10 + r.TEST_SECONDS - 1)
    assert ln.phase == "test"
    ln.tick(10 + r.TEST_SECONDS)
    assert ln.phase == "reverted" and box.applied[-1] == old and box.saved is None


def test_teach_times_out_without_touching_anything():
    box = Box()
    ln = r.Learner(old={}, apply=box.apply, save=box.save)
    ln.start(-5)
    ln.press("ir", 1, 5)
    ln.tick(5 + r.STEP_SECONDS)
    assert ln.phase == "canceled" and box.applied == [] and box.saved is None


def test_apply_failure_reverts():
    calls = []
    ln = r.Learner(old={}, apply=lambda m: calls.append(m) or not m, save=lambda m: None)
    ln.start(-5)
    teach_all(ln)
    assert ln.phase == "failed" and calls[-1] == {}


def test_remote_is_inert_with_standard_buttons(tmp_path):
    rx = r.Receiver("rc0", "cec", "cec", "cec", Path("/dev/null"))
    calls = []
    rem = r.Remote(Prefs(tmp_path), find=lambda: [rx], apply_one=lambda x, m: calls.append(m) or True,
                   touched=tmp_path / "touched")
    rem.poll()
    rem.poll()
    assert calls == [] and not (tmp_path / "settings.json").exists()


def test_remote_keep_apply_and_reset(tmp_path):
    rx = r.Receiver("rc0", "ir", "mceusb", "MCE", Path("/dev/null"))
    calls = []
    found = [rx]
    prefs = Prefs(tmp_path)
    touched = tmp_path / "touched"
    rem = r.Remote(prefs, find=lambda: list(found), apply_one=lambda x, m: calls.append((x.rc, m)) or True,
                   touched=touched)
    ln = rem.learner(random.Random(3))
    ln.start(-5)
    teach_all(ln)
    for a in ln.order:
        ln.press("ir", ln.taught[a].scancode, 1)
    assert ln.phase == "kept" and not rem.standard
    assert r.mapping_from_json(Prefs(tmp_path).get(r.PREF_KEY)) == ln.taught
    # A restart: the saved buttons go on at start, and on a receiver plugged in later
    calls.clear()
    rem2 = r.Remote(Prefs(tmp_path), find=lambda: list(found), apply_one=lambda x, m: calls.append((x.rc, m)) or True,
                    touched=touched)
    rem2.poll()
    assert calls == [("rc0", ln.taught)]
    found.append(r.Receiver("rc1", "ir", "mceusb", "MCE", Path("/dev/null")))
    rem2.poll()
    assert calls[-1] == ("rc1", ln.taught)
    # Reset: standard buttons back on every receiver, the saved setting removed
    assert rem2.reset()
    assert calls[-2:] == [("rc0", {}), ("rc1", {})]
    assert Prefs(tmp_path).get(r.PREF_KEY) is None and rem2.standard


def test_find_receivers(tmp_path):
    sysrc = tmp_path / "rc"
    for name, drv, dev, ev in [("rc0", "cec", "vc4-hdmi-0", "event3"), ("rc1", "mceusb", "Media Center Ed. eHome Infrared Remote Transceiver (1784:0008)", "event5"),
                               ("rc2", "lirc-only", "x", None)]:
        d = sysrc / name
        d.mkdir(parents=True)
        (d / "uevent").write_text(f"NAME=rc-cec\nDRV_NAME={drv}\nDEV_NAME={dev}\n")
        if ev:
            (d / "input7" / ev).mkdir(parents=True)
    rxs = r.find_receivers(sysrc, Path("/dev/input"))
    assert [(x.rc, x.kind, str(x.event)) for x in rxs] == [("rc0", "cec", "/dev/input/event3"), ("rc1", "ir", "/dev/input/event5")]
    assert rxs[1].title.startswith("IR receiver (Media Center")


def test_ioctl_numbers():
    # From include/uapi/linux/input.h, as the C compiler works them out
    assert r.EVIOCGKEYCODE_V2 == 0x80284504
    assert r.EVIOCSKEYCODE_V2 == 0x40284504


def test_first_button_gets_longer():
    ln = r.Learner(old={}, apply=lambda m: True, save=lambda m: None)
    ln.start(0)
    ln.tick(r.STEP_SECONDS + 1)
    assert ln.phase == "teach"
    ln.tick(r.FIRST_SECONDS)
    assert ln.phase == "canceled"


def test_listener_quick_restart():
    import threading
    gate = threading.Event()
    calls = []

    def find():
        calls.append(1)
        gate.wait(0.3)
        return []
    lst = r.Listener(lambda k, s: None, find=find)
    lst.start(); lst.stop(); lst.start()
    assert lst._thread.is_alive() and not lst._stop.is_set()
    lst.stop()


def test_ignores_the_opening_press_and_hdmi_echoes():
    box = Box()
    ln = r.Learner(old={}, apply=box.apply, save=box.save, rng=random.Random(4))
    ln.start(0)
    ln.press("cec", 0x00, 0.3)          # the OK that opened the screen, via the TV
    assert ln.step == 0
    ln.press("ir", 0x445, 2)
    ln.press("cec", 0x01, 2.2)          # one stray HDMI copy: ignored, not taught
    t = 4.0
    for i in range(1, len(r.ACTIONS)):
        ln.press("ir", 0x445 + i, t)
        t += 2
    assert ln.phase == "test" and all(b.kind == "ir" for b in ln.taught.values())
    ln.press("cec", 0x06, t - 1.8)      # echo of the last one, right as the test starts
    assert ln.step == 0 and ln.note == ""
    for a in ln.order:
        t += 2
        ln.press("ir", ln.taught[a].scancode, t)
        ln.press("cec", 0x01, t + 0.2)
    assert ln.phase == "kept"


def test_remote_the_tv_relays_is_not_taught():
    box = Box()
    ln = r.Learner(old={}, apply=box.apply, save=box.save)
    ln.start(0)
    t = 2.0
    for i, _ in enumerate(r.ACTIONS):
        ln.press("ir", 0x445 + i, t)
        ln.press("cec", 0x01 + i, t + 0.2)
        t += 2
    assert ln.phase == "relayed" and box.applied == [] and box.saved is None


def test_mute_ir_only(tmp_path):
    ir = r.Receiver("rc0", "ir", "mceusb", "MCE", Path("/dev/null"))
    cec = r.Receiver("rc1", "cec", "cec", "cec", Path("/dev/null"))
    calls = []
    rem = r.Remote(Prefs(tmp_path), find=lambda: [ir, cec], touched=tmp_path / "t",
                   apply_one=lambda x, m, muted=False: calls.append((x.rc, muted)) or True)
    rem.poll()
    assert calls == []                  # standard buttons, on screen: untouched
    rem.set_muted(True)
    assert calls == [("rc0", True)]
    rem.set_muted(True)
    assert len(calls) == 1
    rem.set_muted(False)
    assert calls[-1] == ("rc0", False)


def test_restore_switches_muted_buttons_back_on(tmp_path, monkeypatch):
    """The app died while another TV input was showing, so its buttons are still off. They
    must be on again before cage starts: it ignores keys a receiver didn't have then."""
    rx = r.Receiver("rc0", "ir", "mceusb", "MCE", Path("/dev/null"))
    calls = []
    monkeypatch.setattr(r, "TOUCHED_FILE", tmp_path / "touched")
    monkeypatch.setattr(r.Remote.__init__, "__defaults__",
                        (lambda: [rx], lambda x, m, muted=False: calls.append((x.rc, muted)) or True, tmp_path / "touched"))
    conf = tmp_path / "c.toml"
    conf.write_text(f'[state]\ndir = "{tmp_path}"\n')
    assert r.main(["restore", "--config", str(conf)]) == 0
    assert calls == []                      # never touched since boot: leave the kernel alone
    (tmp_path / "touched").touch()          # what muting leaves behind
    assert r.main(["restore", "--config", str(conf)]) == 0
    assert calls == [("rc0", False)]
