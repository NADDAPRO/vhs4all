"""A small diary that survives a power cut: events.log in the state folder.

The system journal is kept in RAM to spare the SD card, so when someone fixes a problem by
pulling the plug, the evidence goes with it. This keeps only the few lines that matter:
starts, "Home Movies" button presses and what the TV answered, TV input changes, receivers
coming and going. Arrow presses and what is being watched are not recorded.

SD card wear: lines wait in RAM. An urgent line (a button press, a failure) is written about
2 s later, but never more than one write a minute; the rest are written every 30 minutes at
most. Two files of 200 KB at the most (events.log, events.old.log).

A box without internet may have the wrong date after a power cut, so every line also has the
time since power-on.

    sudo python3 -m vhs4all.eventlog       # show it (run in /opt/vhs4all)

No Qt in here.
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

URGENT_AFTER = 2.0
MIN_GAP = 60.0
LAZY_AFTER = 1800.0
MAX_BYTES = 200_000


def uptime() -> float:
    """Seconds since power-on (0 if unknown)."""
    try:
        return float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return 0.0


def _up_text(s: float) -> str:
    m = int(s // 60)
    return f"{m // 1440}d{m // 60 % 24:02}h{m % 60:02}m"


class EventLog:
    def __init__(self, state_dir: Path, max_bytes: int = MAX_BYTES):
        self.file = Path(state_dir) / "events.log"
        self.old = self.file.with_name("events.old.log")
        self.max_bytes = max_bytes
        self._pending: list[str] = []
        self._due: float | None = None
        self._last_write = -1e9
        self._cond = threading.Condition()
        self._write_lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def add(self, text: str, urgent: bool = False) -> None:
        log.info("Event: %s", text)
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  up {_up_text(uptime())}  {text}\n"
        now = time.monotonic()
        with self._cond:
            self._pending.append(line)
            del self._pending[:-500]                # never grows, even if the card fails
            due = max(now + URGENT_AFTER, self._last_write + MIN_GAP) if urgent else now + LAZY_AFTER
            self._due = due if self._due is None else min(self._due, due)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="eventlog", daemon=True)
                self._thread.start()
            self._cond.notify()

    def _run(self) -> None:
        while True:
            with self._cond:
                while self._due is None or time.monotonic() < self._due:
                    self._cond.wait(None if self._due is None else max(0.01, self._due - time.monotonic()))
            self.flush()

    def flush(self) -> None:
        with self._write_lock:
            with self._cond:
                lines, self._pending, self._due = self._pending, [], None
                if not lines:
                    return
                self._last_write = time.monotonic()
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                if self.file.exists() and self.file.stat().st_size >= self.max_bytes:
                    os.replace(self.file, self.old)
                with open(self.file, "a", encoding="utf-8") as f:
                    f.writelines(lines)
                    f.flush()
                    os.fsync(f.fileno())
            except OSError as e:
                log.warning("Event log not written: %s", e)

    def last(self, containing: str) -> str:
        """The newest line with this text ("" if none), written yet or not."""
        with self._cond:
            pending = list(self._pending)
        try:
            saved = self.file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            saved = []
        return next((x.strip() for x in reversed(saved + pending) if containing in x), "")


def main() -> int:
    from . import config as config_mod
    d = config_mod.load(None).state_dir
    if not os.environ.get("VHS4ALL_CONFIG") and Path("/etc/vhs4all/config.toml").exists():
        d = config_mod.load("/etc/vhs4all/config.toml").state_dir
    found = False
    for name in ("events.old.log", "events.log", "freeze.old.txt", "freeze.txt"):
        try:
            text = (Path(d) / name).read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            continue
        except OSError as e:
            print(f"{e} (use sudo)", file=sys.stderr)
            return 1
        if text:
            found = True
            print(f"--- {name}\n{text}", end="")
    if not found:
        print(f"Nothing recorded yet in {d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
