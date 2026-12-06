"""Switching the TV between the Pi and the cable box.

Kept behind a tiny interface so the dev VM uses MockTv and the Pi uses CecTv.
Everything CEC here is UNTESTED on the Samsung CU8000: see the architecture doc
section 4d for the on-site test plan.
"""
from __future__ import annotations

import logging
import re
import subprocess

log = logging.getLogger(__name__)


class TvControl:
    name = "base"
    is_mock = False

    def setup(self) -> None:
        """Called once at start-up."""

    def switch_to_pi(self) -> bool:
        raise NotImplementedError

    def switch_to_cable(self) -> bool:
        raise NotImplementedError


class MockTv(TvControl):
    name = "mock"
    is_mock = True

    def switch_to_pi(self) -> bool:
        log.info("[mock TV] switch input -> Pi")
        return True

    def switch_to_cable(self) -> bool:
        log.info("[mock TV] switch input -> cable box")
        return True


class CecTv(TvControl):
    """HDMI-CEC through the kernel CEC framework (cec-ctl from v4l-utils)."""
    name = "cec"

    def __init__(self, device: str, cable_pa: str, method: str = "active-source"):
        self.device = device
        self.cable_pa = cable_pa
        self.method = method
        self.own_pa: str | None = None

    def _run(self, *args: str) -> str | None:
        cmd = ["cec-ctl", "-d", self.device, *args]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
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

    def switch_to_pi(self) -> bool:
        if not self.own_pa:
            self.setup()
        ok = self._run("--to", "0", "--image-view-on") is not None
        if self.own_pa:
            ok = self._run("--to", "15", "--active-source", f"phys-addr={self.own_pa}") is not None and ok
        return ok

    def switch_to_cable(self) -> bool:
        if self.method == "set-stream-path":
            return self._run("--to", "15", "--set-stream-path", f"phys-addr={self.cable_pa}") is not None
        return self._run("--to", "15", "--active-source", f"phys-addr={self.cable_pa}") is not None


def make_tv(cfg) -> TvControl:
    if cfg.tv_backend == "cec":
        return CecTv(cfg.cec_device, cfg.cable_physical_address, cfg.cable_switch_method)
    return MockTv()
