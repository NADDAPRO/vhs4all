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

    def switch_to_pi(self) -> bool:
        raise NotImplementedError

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

    def switch_to_pi(self) -> bool:
        log.info("[mock TV] switch input -> Pi")
        return True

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
        m = re.search(r"Physical Address\s*:\s*([0-9a-f.]+)", out or "", re.I)
        self.own_pa = m.group(1) if m else None
        log.info("CEC ready, own physical address %s", self.own_pa)

    def scan(self) -> list[HdmiDevice]:
        return parse_scan(self._run("-S", timeout=45) or "")

    def switch_to_pi(self) -> bool:
        if not self.own_pa:
            self.setup()
        ok = self._run("--to", "0", "--image-view-on") is not None
        if self.own_pa:
            ok = self._run("--to", "15", "--active-source", f"phys-addr={self.own_pa}") is not None and ok
        return ok

    def switch_to_cable(self) -> bool:
        log.info("Back to TV: HDMI %s (%s, %s)", self.cable_port, self.cable_pa, self.method)
        if self.method == "set-stream-path":
            return self._run("--to", "15", "--set-stream-path", f"phys-addr={self.cable_pa}") is not None
        return self._run("--to", "15", "--active-source", f"phys-addr={self.cable_pa}") is not None


def make_tv(cfg) -> TvControl:
    if cfg.tv_backend == "cec":
        return CecTv(cfg.cec_device, cfg.cable_physical_address, cfg.cable_switch_method)
    return MockTv(cfg.cable_physical_address)
