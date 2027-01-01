"""Remote buttons: which button on a remote means Up, Down, Left, Right, OK and Back.

How a remote reaches the app
----------------------------
Every remote the Pi hears is a kernel "rc" device: the TV's own remote over HDMI-CEC, and
any IR receiver (a USB Windows MCE receiver, a GPIO IR sensor, ...). The kernel turns each
button (a "scancode") into a key press using a keymap that deploy/provision.sh installs
(deploy/rc_keymaps/vhs4all-cec.toml, vhs4all-ir.toml). Those key presses go to whatever is on
the screen: the menu (Qt) or a playing movie (mpv).

Teaching new buttons (Settings > Remote buttons) changes those kernel keymaps directly, one
button at a time (the EVIOCSKEYCODE_V2 ioctl on the rc device; the kiosk user is in the
'input' group, no root needed). So a taught button IS an arrow / Enter / Esc everywhere:
menus, movies and the slideshow. Only the six buttons taught are changed: every other
button keeps what the keymap file gives it, and keyboards are never touched.

Standard buttons (nothing taught) = the keymap files exactly. Then the app never touches
the kernel at all, so the feature is inert unless someone uses it.

Saved as "remote_buttons" in state/settings.json (one write when a new set is kept).
Kernel keymaps live in RAM, so the app applies the saved buttons again at start and to
any receiver plugged in later.

Over SSH:
    python3 -m vhs4all.remote               # receivers found, and the taught buttons
    sudo python3 -m vhs4all.remote listen   # show each button press (scancode) as it arrives
    sudo -u vhs python3 -m vhs4all.remote reset   # forget taught buttons (then restart the app)

No Qt in here.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
import random
import select
import struct
import sys
import tempfile
import threading
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .config import REPO_DIR

log = logging.getLogger(__name__)

# The six things a remote button can mean, in the order they are taught.
ACTIONS = ["up", "down", "left", "right", "ok", "back"]
LABELS = {"up": "UP  ▲", "down": "DOWN  ▼", "left": "LEFT  ◀", "right": "RIGHT  ▶",
          "ok": "OK", "back": "BACK"}
TEST_ACTIONS = ["up", "down", "left", "right", "ok"]   # the confirmation test (Back is its own way out)

# Linux key codes (include/uapi/linux/input-event-codes.h): what each action becomes.
# The same keys the keyboard sends, so the menu and mpv understand them already.
KEY_CODES = {
    "KEY_RESERVED": 0, "KEY_ESC": 1, "KEY_ENTER": 28, "KEY_HOME": 102, "KEY_UP": 103,
    "KEY_LEFT": 105, "KEY_RIGHT": 106, "KEY_DOWN": 108, "KEY_PAUSE": 119, "KEY_STOP": 128,
    "KEY_MENU": 139, "KEY_BACK": 158, "KEY_NEXTSONG": 163, "KEY_PLAYPAUSE": 164,
    "KEY_PREVIOUSSONG": 165, "KEY_STOPCD": 166, "KEY_REWIND": 168, "KEY_EXIT": 174,
    "KEY_PLAY": 207, "KEY_FASTFORWARD": 208, "KEY_OK": 0x160, "KEY_SELECT": 0x161,
    "KEY_INFO": 0x166,
}
ACTION_KEY = {"up": 103, "down": 108, "left": 105, "right": 106, "ok": 28, "back": 1}
ACTION_KEYCODES = set(ACTION_KEY.values())

KEYMAP_DIRS = [Path("/etc/rc_keymaps"), REPO_DIR / "deploy" / "rc_keymaps"]
KEYMAP_FILE = {"cec": "vhs4all-cec.toml", "ir": "vhs4all-ir.toml"}
PREF_KEY = "remote_buttons"

# A button held down repeats its scancode every ~100-450 ms (IR ~110 ms, CEC up to ~450).
# The same scancode again within this gap is the same press, not a new one.
HOLD_GAP = 0.6

# In RAM (tmpfs): "the app changed a kernel keymap since boot". Kernel keymaps are lost at
# reboot just like this file, so a crash in the middle of a test is cleaned up on restart
# without touching the SD card.
TOUCHED_FILE = Path(tempfile.gettempdir()) / "vhs4all-remote-touched"   # /tmp: RAM on the Pi, kept across app restarts


# --- Saved buttons ------------------------------------------------------------------

@dataclass(frozen=True)
class Button:
    kind: str           # "cec" (TV remote over HDMI) or "ir" (IR receiver)
    scancode: int

    def to_json(self) -> dict:
        return {"kind": self.kind, "scancode": f"0x{self.scancode:x}"}


Mapping = dict  # action -> Button


def mapping_from_json(data) -> Mapping:
    """The saved buttons, or {} (standard buttons) if anything about them is off."""
    if not isinstance(data, dict):
        return {}
    out = {}
    try:
        for action in ACTIONS:
            b = data.get(action)
            if not isinstance(b, dict) or b.get("kind") not in KEYMAP_FILE:
                return {}
            out[action] = Button(b["kind"], int(str(b["scancode"]), 0))
    except (ValueError, TypeError):
        return {}
    if len(set(out.values())) != len(out):     # one button for two things: refuse
        return {}
    return out


def parse_button(text: str) -> Button | None:
    """"ir:0x800f040d" -> Button("ir", 0x800f040d); None if it doesn't parse."""
    kind, _, code = str(text).strip().partition(":")
    try:
        return Button(kind, int(code, 0)) if kind in KEYMAP_FILE else None
    except ValueError:
        return None


def mapping_to_json(m: Mapping) -> dict | None:
    return {a: m[a].to_json() for a in ACTIONS} if m else None


# --- Kernel keymap files (what "standard" means) -----------------------------------

def keymap_path(kind: str, dirs=None) -> Path | None:
    for d in dirs or KEYMAP_DIRS:
        p = Path(d) / KEYMAP_FILE[kind]
        if p.is_file():
            return p
    return None


def load_keymap(path: Path | None) -> dict[int, int]:
    """scancode -> key code from an ir-keytable .toml keymap ({} if missing/unreadable)."""
    if path is None:
        return {}
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        log.warning("Keymap %s unreadable: %s", path, e)
        return {}
    out = {}
    for proto in data.get("protocols", []):
        for sc, name in (proto.get("scancodes") or {}).items():
            code = KEY_CODES.get(str(name))
            if code is None:
                log.debug("Keymap %s: %s not known here, left alone", path, name)
                continue
            try:
                out[int(str(sc), 0)] = code
            except ValueError:
                pass
    return out


# --- Receivers (kernel rc devices) ---------------------------------------------------

@dataclass
class Receiver:
    rc: str             # rc0, rc1, ...
    kind: str           # "cec" or "ir"
    driver: str         # cec, mceusb, gpio_ir_recv, ...
    name: str           # what the kernel calls it
    event: Path         # /dev/input/eventN

    @property
    def title(self) -> str:
        if self.kind == "cec":
            return "TV remote (through the HDMI cable)"
        return f"IR receiver ({self.name or self.driver})"


def _uevent(path: Path) -> dict:
    out = {}
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            k, _, v = line.partition("=")
            out[k] = v
    except OSError:
        pass
    return out


def find_receivers(sys_rc: Path = Path("/sys/class/rc"), dev_input: Path = Path("/dev/input")) -> list[Receiver]:
    out = []
    try:
        rcs = sorted(sys_rc.glob("rc*"), key=lambda p: (len(p.name), p.name))
    except OSError:
        return out
    for rc in rcs:
        ev = _uevent(rc / "uevent")
        events = sorted(rc.glob("input*/event*"))
        if not events:
            continue          # e.g. a raw-only (lirc) device without key presses
        driver = ev.get("DRV_NAME", "")
        name = ev.get("DEV_NAME", "") or _read(rc / "device" / "name")
        out.append(Receiver(rc.name, "cec" if driver == "cec" else "ir", driver, name,
                            dev_input / events[0].name))
    return out


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


# --- ioctls on the receiver's input device -------------------------------------------

def _ioc(direction: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord("E") << 8) | nr

_KE = struct.Struct("=BBHI32s")                 # struct input_keymap_entry (40 bytes)
EVIOCGKEYCODE_V2 = _ioc(2, 0x04, _KE.size)
EVIOCSKEYCODE_V2 = _ioc(1, 0x04, _KE.size)
INPUT_KEYMAP_BY_INDEX = 1


def _sc_bytes(scancode: int) -> tuple[int, bytes]:
    n = 4 if scancode <= 0xFFFFFFFF else 8
    return n, scancode.to_bytes(n, sys.byteorder).ljust(32, b"\0")


def get_key(fd: int, scancode: int) -> int:
    n, raw = _sc_bytes(scancode)
    buf = bytearray(_KE.pack(0, n, 0, 0, raw))
    fcntl.ioctl(fd, EVIOCGKEYCODE_V2, buf, True)
    return _KE.unpack(buf)[3]


def set_key(fd: int, scancode: int, keycode: int) -> None:
    n, raw = _sc_bytes(scancode)
    fcntl.ioctl(fd, EVIOCSKEYCODE_V2, _KE.pack(0, n, 0, keycode, raw))


def table(fd: int, limit: int = 4096) -> dict[int, int]:
    """The whole kernel keymap of a receiver: scancode -> key code."""
    out = {}
    for i in range(limit):
        buf = bytearray(_KE.pack(INPUT_KEYMAP_BY_INDEX, 0, i, 0, b"\0" * 32))
        try:
            fcntl.ioctl(fd, EVIOCGKEYCODE_V2, buf, True)
        except OSError:
            break
        _, n, _, key, raw = _KE.unpack(buf)
        out[int.from_bytes(raw[:n or 8], sys.byteorder)] = key
    return out


def wanted_table(kind: str, base: dict[int, int], mapping: Mapping) -> dict[int, int]:
    """The keymap a receiver should have: the file, with the taught buttons on top."""
    want = dict(base)
    for action, b in (mapping or {}).items():
        if b.kind == kind:
            want[b.scancode] = ACTION_KEY[action]
    return want


def plan_changes(current: dict[int, int], want: dict[int, int]) -> dict[int, int]:
    """scancode -> key code to set so that `current` matches `want` for the six action
    keys. Buttons mapped to anything else (numbers, volume, ...) are left alone."""
    changes = {sc: kc for sc, kc in want.items() if current.get(sc, 0) != kc}
    for sc, kc in current.items():
        if kc in ACTION_KEYCODES and sc not in want:
            changes[sc] = 0            # KEY_RESERVED removes the entry
    return changes


def apply_to(rx: Receiver, mapping: Mapping, dirs=None, muted: bool = False) -> bool:
    """Make one receiver's kernel keymap = its keymap file + the taught buttons. True if it
    now matches (read back to be sure). muted: no button does anything (the raw presses
    still arrive, so the "go to Home Movies" button can still be seen)."""
    want = {} if muted else wanted_table(rx.kind, load_keymap(keymap_path(rx.kind, dirs)), mapping)
    try:
        fd = os.open(rx.event, os.O_RDWR | os.O_CLOEXEC)
    except OSError as e:
        log.error("Remote: can't open %s (%s): %s", rx.event, rx.title, e)
        return False
    try:
        current = table(fd)
        changes = {sc: 0 for sc, kc in current.items() if kc} if muted else plan_changes(current, want)
        for sc, kc in changes.items():
            set_key(fd, sc, kc)
        ok = all(get_key(fd, sc) == kc for sc, kc in changes.items())
        if changes:
            log.info("Remote: %s: %d button(s) %s%s", rx.title, len(changes), "switched off" if muted else "set",
                     "" if ok else " (READ-BACK MISMATCH)")
        return ok
    except OSError as e:
        log.error("Remote: setting buttons on %s failed: %s", rx.title, e)
        return False
    finally:
        os.close(fd)


# --- Listening for presses (only while the teaching page is open) ---------------------

_EV = struct.Struct("@llHHi")          # struct input_event: timeval, type, code, value
EV_MSC, MSC_SCAN = 4, 4


class Listener:
    """Reads raw button presses (scancodes) from every receiver on a thread and calls
    on_press(kind, scancode) once per press (a held button counts once). Every button
    is reported, mapped or not, so an unknown remote can be taught. Read-only: it doesn't
    grab the device, so the menu still gets its key presses as usual."""

    def __init__(self, on_press, find=find_receivers):
        self.on_press = on_press
        self.find = find
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self):
        if self._thread and self._thread.is_alive():
            if not self._stop.is_set():
                return                          # already listening
            self._thread.join(2)                # a quick retry: let the old one finish first
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="remote-listen", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _run(self):
        while not self._stop.is_set():
            try:
                self._listen()
            except Exception:       # must never go deaf: the wake button depends on this thread
                log.exception("Remote: listening failed; starting again in 2 s")
                self._stop.wait(2)

    def _listen(self):
        fds: dict[int, Receiver] = {}
        last: dict[str, tuple[int, float]] = {}
        next_scan = 0.0
        try:
            while not self._stop.is_set():
                if time.monotonic() >= next_scan:           # receivers plugged in or out
                    next_scan = time.monotonic() + 3
                    have = {r.event for r in fds.values()}
                    for rx in self.find():
                        if rx.event not in have:
                            try:
                                fds[os.open(rx.event, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)] = rx
                            except OSError as e:
                                log.warning("Remote: can't read %s: %s", rx.event, e)
                if not fds:
                    self._stop.wait(1)
                    continue
                ready, _, _ = select.select(list(fds), [], [], 0.5)
                for fd in ready:
                    rx = fds[fd]
                    try:
                        data = os.read(fd, _EV.size * 64)
                    except BlockingIOError:
                        continue
                    except OSError:                         # unplugged
                        os.close(fd)
                        del fds[fd]
                        continue
                    for i in range(0, len(data) - _EV.size + 1, _EV.size):
                        _, _, typ, code, value = _EV.unpack_from(data, i)
                        if typ == EV_MSC and code == MSC_SCAN:
                            sc = value & 0xFFFFFFFF
                            now = time.monotonic()
                            prev = last.get(rx.kind)
                            last[rx.kind] = (sc, now)
                            if prev and prev[0] == sc and now - prev[1] < HOLD_GAP:
                                continue                    # still held
                            self.on_press(rx.kind, sc)
        finally:
            for fd in fds:
                os.close(fd)


# --- Teaching, then testing -----------------------------------------------------------

FIRST_SECONDS = 90     # time to read the screen and pick up the remote before the first button
STEP_SECONDS = 30      # no press for this long while teaching: give up, nothing changed
# A remote aimed at the TV can reach the box twice: as IR into the receiver, and again a
# moment later through the TV over HDMI-CEC (the TV passes on buttons it understands).
SETTLE = 1.0           # presses right after teaching/testing starts belong to the screen before
ECHO = 1.0             # the same press arriving again from the other kind of receiver
RELAYED = 3            # this many IR presses also came through the TV: it's a TV remote
TEST_SECONDS = 20      # no correct press for this long while testing: back to the old buttons


@dataclass
class Learner:
    """Teach: press each of ACTIONS in turn (a button already taken is refused).
    Test: the new buttons are switched on; press 5 of them in random order, each within
    TEST_SECONDS, or the old buttons come back by themselves (like a TV's or Windows'
    "keep this screen setting?"). Only a passed test keeps the new buttons.

    apply(mapping) -> bool switches a set of buttons on; save(mapping) keeps it."""
    old: Mapping
    apply: object
    save: object
    rng: random.Random = field(default_factory=random.Random)
    phase: str = "teach"              # teach, test, kept, reverted, canceled, failed
    taught: dict = field(default_factory=dict)
    order: list = field(default_factory=list)
    step: int = 0
    deadline: float = 0.0
    note: str = ""                    # one line about the last press (refused, wrong button)
    quiet_until: float = 0.0
    last: tuple = ("", -1e9)          # (kind, when) of the last press that counted
    echoes: int = 0                   # presses that also came through the TV while teaching

    def start(self, now: float):
        self.phase, self.taught, self.step, self.note = "teach", {}, 0, ""
        self.deadline = now + FIRST_SECONDS
        self.quiet_until = now + SETTLE       # the OK that opened this screen, and its HDMI echo
        self.last = ("", -1e9)
        self.echoes = 0

    @property
    def active(self) -> bool:
        return self.phase in ("teach", "test")

    @property
    def action(self) -> str:
        if self.phase == "teach":
            return ACTIONS[self.step]
        if self.phase == "test":
            return self.order[self.step]
        return ""

    def press(self, kind: str, scancode: int, now: float):
        if not self.active or now < self.quiet_until:
            return
        if kind != self.last[0] and now - self.last[1] < ECHO:
            if self.phase == "teach" and self.last[0] == "ir":
                self.echoes += 1
            return                            # the same press, through the TV as well
        self.last = (kind, now)
        b = Button(kind, scancode)
        if self.phase == "teach":
            taken = next((a for a, x in self.taught.items() if x == b), None)
            if taken:
                self.note = f"That button is already {LABELS[taken].split()[0]}. Press a different one."
                self.deadline = now + STEP_SECONDS
                return
            self.taught[self.action] = b
            self.note = ""
            self.step += 1
            self.deadline = now + STEP_SECONDS
            if self.step == len(ACTIONS):
                if self.echoes >= RELAYED:
                    # The TV passes this remote's buttons on to the box already: it works
                    # untaught, and taught it would count every press twice.
                    self.phase = "relayed"
                    return
                self._begin_test(now)
            return
        # test
        if b == self.taught[self.action]:
            self.note = ""
            self.step += 1
            self.deadline = now + TEST_SECONDS
            if self.step == len(self.order):
                self.phase = "kept"
                self.save(dict(self.taught))
        else:
            other = next((a for a, x in self.taught.items() if x == b), None)
            self.note = (f"That was {LABELS[other].split()[0]}." if other
                         else "That button isn't one of the new ones.")

    def _begin_test(self, now: float):
        self.order = TEST_ACTIONS[:]
        self.rng.shuffle(self.order)
        self.step = 0
        self.phase = "test"
        self.deadline = now + TEST_SECONDS
        self.quiet_until = now + SETTLE       # the HDMI echo of the last button taught
        if not self.apply(dict(self.taught)):
            self.apply(self.old)
            self.phase = "failed"

    def tick(self, now: float):
        if self.active and now >= self.deadline:
            self.cancel()

    def cancel(self):
        if self.phase == "test":
            self.apply(self.old)
            self.phase = "reverted"
        elif self.phase == "teach":
            self.phase = "canceled"

    def seconds_left(self, now: float) -> int:
        return max(0, int(self.deadline - now + 0.999)) if self.active else 0


# --- The whole thing, for the app ------------------------------------------------------

class Remote:
    """Taught buttons: load, apply (now and to receivers plugged in later), teach, reset."""

    def __init__(self, prefs, find=find_receivers, apply_one=apply_to, touched: Path = TOUCHED_FILE):
        self.prefs = prefs
        self.find = find
        self.apply_one = apply_one
        self.touched = touched
        self.mapping: Mapping = mapping_from_json(prefs.get(PREF_KEY))
        self._seen: set = set()
        self.active: Mapping = {}           # what the kernel has right now (taught or under test)
        self.muted = False                  # IR buttons off: another TV input is showing

    @property
    def standard(self) -> bool:
        return not self.mapping

    def receivers(self) -> list[Receiver]:
        try:
            return self.find()
        except Exception:
            log.exception("Remote: looking for receivers failed")
            return []

    def _needs_touch(self, mapping: Mapping) -> bool:
        # Standard buttons and the kernel never touched since boot: leave the kernel alone.
        return bool(mapping) or self.muted or self.touched.exists()

    def _one(self, rx, mapping) -> bool:
        if self.muted and rx.kind == "ir":
            return self.apply_one(rx, mapping, muted=True)
        return self.apply_one(rx, mapping)

    def set_muted(self, muted: bool) -> bool:
        """IR receivers' buttons off (another input is on the TV) or back on."""
        if muted == self.muted:
            return True
        self.muted = muted
        log.info("Remote: IR buttons %s", "off (another TV input is showing)" if muted else "on")
        irs = [rx for rx in self.receivers() if rx.kind == "ir"]
        return self.apply(self.active if self.active else self.mapping, irs)

    def apply(self, mapping: Mapping, receivers=None) -> bool:
        if not self._needs_touch(mapping):
            self.active = {}
            return True
        try:
            self.touched.touch()
        except OSError:
            pass
        ok = True
        for rx in receivers if receivers is not None else self.receivers():
            ok = self._one(rx, mapping) and ok
        self.active = dict(mapping)
        return ok

    def poll(self) -> list[Receiver]:
        """Every few seconds: a receiver plugged in (or the app just started) gets the
        current buttons. Returns the receivers found."""
        found = self.receivers()
        new = [rx for rx in found if (rx.rc, str(rx.event)) not in self._seen]
        self._seen = {(rx.rc, str(rx.event)) for rx in found}
        if new:
            for rx in new:
                log.info("Remote: found %s (%s, %s)", rx.title, rx.rc, rx.event)
            self.apply(self.active if self.active else self.mapping, new)
        return found

    def keep(self, mapping: Mapping):
        self.mapping = dict(mapping)
        self.active = dict(mapping)
        self.prefs.set(PREF_KEY, mapping_to_json(mapping))      # the one SD card write
        log.info("Remote: new buttons kept: %s", describe(mapping))

    def reset(self) -> bool:
        """Standard buttons again."""
        ok = self.apply({})
        if self.prefs.get(PREF_KEY) is not None:
            self.prefs.set(PREF_KEY, None)
        self.mapping = {}
        log.info("Remote: back to the standard buttons")
        return ok

    def learner(self, rng=None) -> Learner:
        return Learner(old=dict(self.mapping), apply=self.apply, save=self.keep,
                       rng=rng or random.Random())


def describe(mapping: Mapping) -> str:
    if not mapping:
        return "standard"
    return ", ".join(f"{a}={mapping[a].kind}:0x{mapping[a].scancode:x}" for a in ACTIONS)


# --- SSH helper ------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    from . import config as config_mod
    from .media import Prefs

    ap = argparse.ArgumentParser(prog="python3 -m vhs4all.remote", description=__doc__.split("\n")[0])
    ap.add_argument("command", nargs="?", default="show", choices=["show", "listen", "reset", "restore"])
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    cfg = config_mod.load(args.config)
    prefs = Prefs(cfg.state_dir)

    if args.command == "show":
        rxs = find_receivers()
        print("Receivers:" if rxs else "Receivers: none found (no HDMI-CEC, no IR receiver)")
        for rx in rxs:
            km = keymap_path(rx.kind)
            print(f"  {rx.rc}  {rx.title}  driver={rx.driver}  {rx.event}  keymap={km or 'none'}")
        m = mapping_from_json(prefs.get(PREF_KEY))
        print(f"Buttons: {describe(m)}  ({prefs.file})")
        return 0
    if args.command == "reset":
        prefs.set(PREF_KEY, None)
        print(f"Taught buttons forgotten ({prefs.file}).")
        print("Restart the app (sudo systemctl restart vhs4all-kiosk) or the Pi to apply.")
        return 0
    if args.command == "restore":
        # Before the compositor starts (vhs4all-kiosk.service): every button on. Muting takes
        # the keys off the receiver's input device, and a compositor ignores keys that weren't
        # there when it opened the device, even after they are switched back on.
        logging.basicConfig(level=logging.INFO)
        remote = Remote(prefs)
        return 0 if remote.apply(remote.mapping) else 1
    # listen
    print("Press buttons on the remote (Ctrl+C to stop). Kind, scancode, and what it does now:")
    maps = {k: load_keymap(keymap_path(k)) for k in KEYMAP_FILE}
    names = {v: k for k, v in KEY_CODES.items()}

    def show(kind, sc):
        key = maps[kind].get(sc)
        does = names.get(key, f"key {key}") if key else "nothing (not in the keymap file)"
        print(f"  {kind:3}  0x{sc:08x}   {does}", flush=True)
    lst = Listener(show)
    lst.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        lst.stop()
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
