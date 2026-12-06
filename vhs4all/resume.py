"""Remember where each movie was stopped. Survives power cuts (atomic writes).

Stored as JSON in the state dir, keyed by the movie's path relative to the
Movies folder, so it keeps working if the drive mounts somewhere else.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

log = logging.getLogger(__name__)

MIN_RESUME = 60.0      # stopped in the first minute: just start over next time
END_MARGIN = 90.0      # stopped in the last 90 s (credits/snow): treat as finished
REWIND = 5.0           # resume a few seconds early so they recognise the scene


class ResumeStore:
    def __init__(self, state_dir: Path):
        self.file = Path(state_dir) / "resume.json"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self._data: dict[str, dict] = self._read()

    def _read(self) -> dict:
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            log.warning("Resume file unreadable, starting fresh: %s", e)
            return {}

    def _write(self) -> None:
        tmp = self.file.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.file)

    def get(self, key: str) -> float:
        """Seconds to start from, or 0 for 'from the beginning'."""
        entry = self._data.get(key)
        if not entry:
            return 0.0
        return max(0.0, float(entry.get("pos", 0)) - REWIND)

    def duration(self, key: str) -> float | None:
        entry = self._data.get(key)
        return float(entry["dur"]) if entry and entry.get("dur") else None

    def save(self, key: str, pos: float | None, dur: float | None, finished: bool = False) -> None:
        if not finished and (pos is None or pos < MIN_RESUME):
            # Backed out in the first minute (e.g. picked "Start over" by
            # mistake): keep whatever resume point was there before.
            return
        if finished or (dur and pos > dur - END_MARGIN):
            if key in self._data:
                del self._data[key]
                self._write()
            return
        self._data[key] = {"pos": round(pos, 1), "dur": round(dur, 1) if dur else None,
                           "updated": int(time.time())}
        self._write()

    def clear(self, key: str) -> None:
        self.save(key, None, None, finished=True)
