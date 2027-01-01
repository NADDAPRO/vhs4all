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
        self.played_file = self.file.with_name("last-played.json")
        self._last, self._played = self._read_played()

    def _read_played(self) -> tuple[str | None, dict[str, float]]:
        try:
            d = json.loads(self.played_file.read_text(encoding="utf-8"))
            return d["last"], {k: float(v) for k, v in d["pos"].items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.warning("Last-played file unreadable: %s", e)
        # Nothing recorded yet (an older version ran here): use the resume points.
        try:
            return (max(self._data, key=lambda k: self._data[k].get("updated", 0), default=None),
                    {k: float(e["pos"]) for k, e in self._data.items()})
        except (KeyError, TypeError, ValueError, AttributeError):
            return None, {}

    @property
    def last_played(self) -> str | None:
        """The movie that played last, also if it was finished or only just started."""
        return self._last

    def last_position(self, key: str) -> float | None:
        """Where this movie was last playing. Unlike get(), kept when it is finished."""
        return self._played.get(key)

    def set_played(self, key: str, pos: float) -> None:
        self._last = key
        self._played[key] = round(pos, 1)
        self._replace(self.played_file, {"last": key, "pos": self._played})

    def _read(self) -> dict:
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            log.warning("Resume file unreadable, starting fresh: %s", e)
            return {}

    def _write(self) -> None:
        self._replace(self.file, self._data)

    @staticmethod
    def _replace(file: Path, data: dict) -> None:
        tmp = file.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, file)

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
