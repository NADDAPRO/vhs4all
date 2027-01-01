"""Switching the TV between the Pi and the cable box.

Kept behind a tiny interface so the dev VM uses MockTv and the Pi uses CecTv.

"Back to TV" always goes to ONE chosen HDMI port (Settings > Back to TV), never
"the input we came from": the residents may have wandered through other inputs
on the way to the Pi, and a port keeps working when the cable box is swapped for
another one plugged into the same jack. Tested on a Vizio: it follows the switch
even to a device that doesn't speak CEC. Still to test on the facility Samsung.
"""
from __future__ import annotations

import logging
import re
import subprocess
import threading
import time
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass
class HdmiDevice:
    port: int          # TV input number (HDMI n)
    address: str       # CEC physical address, e.g. "2.0.0.0", or "2.1.0.0" behind a receiver
    name: str          # what the device calls itself ("" if it doesn't say)
    kind: str          # "Playback", "Tuner", "Recording", "Audio System", ...


def port_of(address: str) -> int:
    """HDMI input number from a CEC physical address ("3.0.0.0" -> 3, "0.0.0.0" -> 0)."""
    try:
        return int(address.split(".")[0], 16)
    except (ValueError, IndexError):
        return 0


NO_ADDRESS = "f.f.f.f"        # what the kernel says while the TV isn't giving the HDMI port an address


def parse_adapter(text: str) -> tuple[str | None, bool]:
    """Plain `cec-ctl -d DEV` output -> (own physical address or None, registered on the bus)."""
    pa = re.search(r"Physical Address\s*:\s*([0-9a-f.]+)", text, re.I)
    mask = re.search(r"Logical Address Mask\s*:\s*0x([0-9a-f]+)", text, re.I)
    addr = pa.group(1).lower() if pa else None
    return (None if addr == NO_ADDRESS else addr), (int(mask.group(1), 16) != 0 if mask else True)


def tx_ok(text: str | None) -> bool:
    """Did the message go out and (unless a broadcast) get acknowledged? cec-ctl exits 0 either
    way: when the kernel refuses a message (no HDMI address) the "Sequence:" line is missing,
    and when nobody acknowledged it there is a "Tx, Not Acknowledged ..." line."""
    return bool(text) and "Sequence:" in text and not re.search(
        r"\bTx,.*(Not Acknowledged|Max Retries|Low Drive|Error|Timeout|Aborted)", text)


def port_address(port: int) -> str:
    return f"{port:x}.0.0.0"


def parse_scan(text: str) -> list[HdmiDevice]:
    """Parse `cec-ctl -S`: one 'System Information for device N (...)' block per device."""
    out = []
    for block in re.split(r"System Information for device ", text)[1:]:
        pa = re.search(r"Physical Address\s*:\s*([0-9a-f.]+)", block, re.I)
        if not pa:
            continue
        name = re.search(r"OSD Name\s*:\s*'([^']*)'", block)       # quoted only when it answered
        kind = re.search(r"Primary Device Type\s*:\s*(.+)", block)
        port = port_of(pa.group(1))
        if port == 0:                                                 # the TV itself
            continue
        out.append(HdmiDevice(port, pa.group(1), (name.group(1).strip() if name else ""),
                              kind.group(1).strip() if kind else ""))
    return sorted(out, key=lambda d: (d.port, d.address))


def tv_port_rows(devices: list[HdmiDevice], chosen: int, own: int, scanned: bool) -> list[dict]:
    """Rows for Settings > Back to TV: HDMI 1..4 (more if a device or the choice is
    higher up), what answered on each, which one is chosen, which one is us.
    Names are only hints: the choice is the port, so a new cable box in the same
    jack keeps working."""
    last = max([4, chosen, own] + [d.port for d in devices])
    # On demand only: the scan keeps the HDMI-CEC line busy for ~20 s, and the TV
    # remote's buttons travel on that same line, so the remote feels slow meanwhile.
    rows = [{"kind": "rescan", "port": 0,
             "title": "Look for devices again" if scanned else "Show what's on each input",
             "detail": "Asks each input for its name. Takes about 20 seconds; the remote is slow meanwhile.",
             "current": False, "own": False}]
    for port in range(1, last + 1):
        here = [d for d in devices if d.port == port and d.address != port_address(own)]
        if port == own:
            detail = "This box (Home Movies)"
        elif here:
            detail = "  ·  ".join(d.name or d.kind or "A device" for d in here)
        elif scanned:
            detail = "Nothing answered (a box that doesn't speak HDMI-CEC can still be here)"
        else:
            detail = ""
        rows.append({"kind": "port", "port": port, "title": f"HDMI {port}", "detail": detail,
                     "current": port == chosen, "own": port == own})
    return rows


class TvControl:
    name = "base"
    is_mock = False
    address_lost = False
    announced_ok = False                # the last switch request did go out

    def __init__(self, cable_pa: str = "1.0.0.0"):
        self.cable_pa = cable_pa

    @property
    def cable_port(self) -> int:
        return port_of(self.cable_pa)

    def set_cable_port(self, port: int) -> None:
        self.cable_pa = port_address(port)
        log.info("Back to TV now goes to HDMI %s (%s)", port, self.cable_pa)

    @property
    def own_port(self) -> int:
        return 0

    def setup(self) -> None:
        """Called once at start-up."""

    def scan(self) -> list[HdmiDevice]:
        """Devices on the TV's HDMI inputs (only those that speak CEC show up)."""
        return []

    def switch_to_pi(self) -> str:
        """Ask the TV to show this box. May take a while (a TV that is waking up): run it on a
        worker thread. Returns one line for the event log: what happened."""
        raise NotImplementedError

    def cancel_switch(self) -> None:
        """The person chose something else: a switch_to_pi still under way must not go on."""

    def switch_to_cable(self) -> bool:
        raise NotImplementedError


class MockTv(TvControl):
    name = "mock"
    is_mock = True

    @property
    def own_port(self) -> int:
        return 3

    def scan(self) -> list[HdmiDevice]:
        return [HdmiDevice(1, "1.0.0.0", "Cable Box", "Tuner"),
                HdmiDevice(3, "3.0.0.0", "Home Movies", "Playback")]

    def switch_to_pi(self) -> str:
        log.info("[mock TV] switch input -> Pi")
        return "pretend TV switched"

    def switch_to_cable(self) -> bool:
        log.info("[mock TV] switch input -> HDMI %s", self.cable_port)
        return True


class CecTv(TvControl):
    """HDMI-CEC through the kernel CEC framework (cec-ctl from v4l-utils)."""
    name = "cec"

    def __init__(self, device: str, cable_pa: str, method: str = "active-source"):
        super().__init__(cable_pa)
        self.device = device
        self.method = method
        self.own_pa: str | None = None
        self.address_lost = False           # gave up: the TV answers but we have no HDMI address
        self._turn = 0                      # the newest switch request; older ones stop
        self._turn_lock = threading.Lock()
        self._busy = threading.Lock()       # one switch at a time

    @property
    def own_port(self) -> int:
        return port_of(self.own_pa or "")

    def _run(self, *args: str, timeout: float = 10) -> str | None:
        cmd = ["cec-ctl", "-d", self.device, *args]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            log.error("CEC %s failed: %s", args, e)
            return None
        if r.returncode != 0:
            log.error("CEC %s exit %s: %s", args, r.returncode, r.stderr.strip())
            return None
        return r.stdout

    def setup(self) -> None:
        out = self._run("--playback", "--osd-name", "Home Movies")
        self.own_pa = parse_adapter(out or "")[0] or self.own_pa
        log.info("CEC ready, own physical address %s", self.own_pa)

    def _adapter(self) -> tuple[str | None, bool]:
        pa, registered = parse_adapter(self._run() or "")
        self.own_pa = pa or self.own_pa
        return pa, registered

    def scan(self) -> list[HdmiDevice]:
        return parse_scan(self._run("-S", timeout=45) or "")

    ADDRESS_WAIT = 20.0      # a TV waking from standby can take this long to answer
    REPEAT_AFTER = 3.0

    def cancel_switch(self) -> None:
        with self._turn_lock:
            self._turn += 1

    def _wake_tv(self) -> str:
        """"Image View On": the TV turns on if it is in standby."""
        out = self._run("--to", "0", "--image-view-on")
        return "cec-ctl failed" if out is None else ("TV answered" if tx_ok(out) else "TV did not answer")

    def switch_to_pi(self) -> str:
        """Wake the TV, then announce this box as the active source.

        Nothing learned at start-up is trusted here: the TV may have been off, unplugged or
        moved to another HDMI port since. In standby some TVs take the HDMI address away and
        only hear "Image View On", so that goes first (kernel docs, admin-guide/media/cec);
        then wait for the address, register again if the kernel has lost that, announce, and
        announce once more, because broadcasts aren't acknowledged and a TV that is still
        starting up can miss the first."""
        with self._turn_lock:
            self._turn += 1
            turn = self._turn
        with self._busy:
            if turn != self._turn:
                return "replaced by a newer press"
            self.address_lost = False
            before, registered = self._adapter()
            notes = [f"address {before or 'none'}" + ("" if registered else ", not registered"), self._wake_tv()]
            give_up = time.monotonic() + self.ADDRESS_WAIT
            pa = before
            while not (pa and registered):
                if pa:
                    self.setup()
                    if notes[-1] != "registered again":
                        notes.append("registered again")
                if turn != self._turn:
                    return "; ".join(notes + ["stopped: something else was chosen"])
                if time.monotonic() >= give_up:
                    # The kernel reads the address when the TV's HDMI signal comes back; if that
                    # one read fails it doesn't try again, and refuses to announce anything.
                    # A TV that is off, unplugged or gone doesn't answer: nothing is broken then.
                    answer = self._wake_tv()
                    self.address_lost = answer == "TV answered"
                    return "; ".join(notes + [f"GAVE UP: no HDMI address in {self.ADDRESS_WAIT:.0f} s, {answer}"])
                time.sleep(1)
                pa, registered = self._adapter()
            self.announced_ok = False
            for attempt in (1, 2):
                if attempt == 2:
                    end = time.monotonic() + self.REPEAT_AFTER
                    while time.monotonic() < end:
                        if turn != self._turn:
                            return "; ".join(notes + ["not repeated: something else was chosen"])
                        time.sleep(0.05)
                    self._wake_tv()
                out = self._run("--to", "15", "--active-source", f"phys-addr={pa}")
                self.announced_ok = self.announced_ok or tx_ok(out)
                notes.append(f"announced {pa}" if tx_ok(out) else "ANNOUNCE FAILED")
            out = self._run("--to", "0", "--give-device-power-status") or ""
            m = re.search(r"pwr-state:\s*(\S+)", out)
            notes.append(f"TV power: {m.group(1) if m else 'no answer'}")
            return "; ".join(notes)

    def switch_to_cable(self) -> bool:
        self.cancel_switch()
        log.info("Back to TV: HDMI %s (%s, %s)", self.cable_port, self.cable_pa, self.method)
        if self.method == "set-stream-path":
            return self._run("--to", "15", "--set-stream-path", f"phys-addr={self.cable_pa}") is not None
        return self._run("--to", "15", "--active-source", f"phys-addr={self.cable_pa}") is not None


def make_tv(cfg) -> TvControl:
    if cfg.tv_backend == "cec":
        return CecTv(cfg.cec_device, cfg.cable_physical_address, cfg.cable_switch_method)
    return MockTv(cfg.cable_physical_address)
