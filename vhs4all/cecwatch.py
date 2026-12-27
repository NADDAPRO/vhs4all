"""Is this box the TV input on screen right now? Watches HDMI-CEC and writes the answer
to a small file in RAM for the app, which then ignores IR remote buttons while another
input is showing (otherwise a remote pressed while watching cable would move the hidden
menu, or start a movie nobody can see).

The TV says which input is showing when it switches (ROUTING_CHANGE; some TVs send
SET_STREAM_PATH, ROUTING_INFORMATION or a device's ACTIVE_SOURCE instead). Seeing every
message needs CEC "monitor" mode (CAP_NET_ADMIN), so this runs as its own small service
(deploy/vhs4all-cec-watch.service), not inside the app. It only listens: nothing is sent.

    python3 -m vhs4all.cecwatch [--device /dev/cec0] [--state FILE]

Fails open: until the TV has said otherwise, the answer is "unknown", and the app treats
"unknown" like "on screen", so a TV that never says anything can't make the remote go dead.
The answer can also be wrong: a TV may say nothing when it is turned off on one input and on
again on another, and our own "show me" message counts even if the TV ignored it. So it may
only ever mute the arrows; the "Go to Home Movies" button must work whatever it says.
No Qt in here.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

log = logging.getLogger(__name__)

STATE_FILE = Path("/run/vhs4all-tv/state.json")
NO_ADDRESS = "f.f.f.f"

_PA = r"([0-9a-f]\.[0-9a-f]\.[0-9a-f]\.[0-9a-f])"
_HEAD = re.compile(r"^(Received from|Transmitted by) .*?: ([A-Z_]+) \(0x[0-9a-f]+\)", re.I)
_ARG = re.compile(r"^\s+([a-z-]+): " + _PA + r"\s*$", re.I)
_STATE = re.compile(r"^(?:Event: State Change: PA:|\s*Physical Address\s*:)\s*" + _PA, re.I)

# message -> the argument that names the input now showing
SHOWING = {"ROUTING_CHANGE": "new-phys-addr", "ROUTING_INFORMATION": "phys-addr",
           "SET_STREAM_PATH": "phys-addr", "ACTIVE_SOURCE": "phys-addr"}


def below(own: str, active: str) -> bool:
    """True if `own` is `active` or sits behind it (e.g. this box 3.1.0.0 behind an AV
    receiver at 3.0.0.0 that the TV is showing). 0.0.0.0 is the TV itself: not us."""
    a, o = active.split("."), own.split(".")
    if active == "0.0.0.0":
        return False
    for x, y in zip(a, o):
        if x == "0":
            return True
        if x != y:
            return False
    return True


class Watch:
    """Feed it cec-ctl --monitor output, line by line; .on_screen is True/False/None."""

    def __init__(self, own: str | None = None):
        self.own = own if own and own != NO_ADDRESS else None
        self.active: str | None = None
        self.standby: float | None = None      # when the TV last said it was turning off
        self._msg: str | None = None

    @property
    def on_screen(self) -> bool | None:
        if self.own is None or self.active is None:
            return None
        return below(self.own, self.active)

    def feed(self, line: str) -> bool:
        """Returns True if the answer may have changed."""
        m = _STATE.match(line)
        if m:
            pa = m.group(1).lower()
            if pa != NO_ADDRESS and pa != self.own:     # f.f.f.f = a 30 ms HDMI blip: ignore
                self.own = pa
                return True
            return False
        m = _HEAD.match(line)
        if m:
            self._msg = m.group(2).upper()
            if self._msg == "STANDBY" and line.lower().startswith("received from tv"):
                self.standby = time.time()      # for the event log only
                return True
            return False
        m = _ARG.match(line)
        if m and self._msg in SHOWING and m.group(1).lower() == SHOWING[self._msg]:
            self.active = m.group(2).lower()
            self._msg = None
            return True
        if not line.startswith(("\t", " ")):
            self._msg = None
        return False

    def state(self) -> dict:
        return {"on_screen": self.on_screen, "active": self.active, "own": self.own,
                "standby": self.standby, "time": time.time()}


def read_state(path: Path = STATE_FILE) -> dict:
    """For the app. {} if there is no watcher (dev VM, service off): treat as on screen."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m vhs4all.cecwatch")
    ap.add_argument("--device", help="default: [tv] cec_device in config.toml")
    ap.add_argument("--config", help="path to config.toml")
    ap.add_argument("--state", default=str(STATE_FILE))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    path = Path(args.state)
    if not args.device:
        from . import config as config_mod
        args.device = config_mod.load(args.config).cec_device
    cmd = ["cec-ctl", "-d", args.device, "--monitor"]
    if shutil.which("stdbuf"):
        cmd = ["stdbuf", "-oL", *cmd]          # line by line, not in 4 KB lumps
    watch = Watch()
    write_state(path, watch.state())
    while True:
        log.info("watching %s", args.device)
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        except OSError as e:
            log.error("cec-ctl: %s", e)
            time.sleep(10)
            continue
        for line in p.stdout:
            if watch.feed(line.rstrip("\n")):
                st = watch.state()
                write_state(path, st)
                log.info("TV shows %s; this box is %s: %s", st["active"], st["own"],
                         {True: "on screen", False: "not on screen", None: "unknown"}[st["on_screen"]])
        p.wait()
        log.warning("cec-ctl stopped (%s); again in 5 s", p.returncode)
        # Don't keep a stale "not on screen" while blind: back to unknown (= remote works).
        watch.active = None
        write_state(path, watch.state())
        time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
