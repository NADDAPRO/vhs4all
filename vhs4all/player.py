"""Run mpv as a separate process and watch it over its JSON IPC socket.

mpv owns the screen and the keys while a movie plays (see config/mpv/input.conf).
Running it as a child process keeps a crashing/hanging decoder from taking the
menu down with it. No Qt in here, so a web UI could reuse it.
"""
from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)


@dataclass
class PlaybackResult:
    position: float | None     # last known time-pos (seconds)
    duration: float | None
    finished: bool             # reached the end of the file
    error: bool                # mpv could not play it (bad/missing file, crash)


class MpvPlayer:
    def __init__(self, mpv_binary: str, config_dir: Path, hwdec: str = "auto-safe",
                 extra_args: list[str] | None = None):
        self.mpv_binary = mpv_binary
        self.config_dir = Path(config_dir)
        self.hwdec = hwdec
        self.extra_args = extra_args or []
        self.sock_path = os.path.join(tempfile.gettempdir(), f"vhs4all-mpv-{os.getuid()}.sock")
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()

    @property
    def playing(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def command_line(self, path: Path, start: float, extra: list[str] | None = None) -> list[str]:
        args = [
            self.mpv_binary,
            f"--config-dir={self.config_dir}",
            f"--input-ipc-server={self.sock_path}",
            f"--hwdec={self.hwdec}",
            "--fs",
            "--force-window=immediate",   # black window at once, no desktop flash
            "--keep-open=no",             # end of movie -> mpv exits -> back to menu
            "--idle=no",
            "--no-terminal",
            "--title=VHS4all player",
        ]
        if start > 0:
            args.append(f"--start={start:.1f}")
        args += self.extra_args + (extra or [])
        args += ["--", str(path)]
        return args

    def play(self, path: Path, start: float,
             on_progress: Callable[[float | None, float | None], None],
             on_done: Callable[[PlaybackResult], None],
             extra: list[str] | None = None) -> None:
        """Start playback and return at once. Callbacks run on a worker thread."""
        with self._lock:
            if self.playing:
                raise RuntimeError("already playing")
            try:
                os.unlink(self.sock_path)
            except FileNotFoundError:
                pass
            cmd = self.command_line(path, start, extra)
            log.info("mpv: %s", " ".join(cmd))
            self._proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL)
        threading.Thread(target=self._watch, args=(self._proc, on_progress, on_done),
                         daemon=True, name="mpv-watch").start()

    def stop(self) -> None:
        proc = self._proc
        if proc and proc.poll() is None:
            # Silence the sound before quitting. On the Pi's HDMI audio, quitting mpv in
            # the middle of a sound (Back pressed a second or two into a movie) once left
            # the TV repeating the last bit of audio until the next movie played.
            # Mute + pause first, give the audio device a moment to play out silence, then quit.
            self._send({"command": ["set_property", "mute", True]})
            self._send({"command": ["set_property", "pause", True]})
            time.sleep(0.25)
            self._send({"command": ["quit"]})
            try:
                proc.wait(3)
            except subprocess.TimeoutExpired:
                proc.kill()

    def send_key(self, mpv_key: str) -> None:
        """Press a key inside mpv (used when the menu window still has focus)."""
        if self.playing:
            self._send({"command": ["keypress", mpv_key]})

    # --- internals -------------------------------------------------------

    def _send(self, msg: dict) -> None:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(1)
                s.connect(self.sock_path)
                s.sendall((json.dumps(msg) + "\n").encode())
        except OSError:
            pass

    def _connect(self, proc: subprocess.Popen) -> socket.socket | None:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(self.sock_path)
                return s
            except OSError:
                s.close()
                time.sleep(0.1)
        return None

    def _watch(self, proc, on_progress, on_done) -> None:
        pos = dur = None
        end_reason = None
        s = self._connect(proc)
        if s:
            s.settimeout(1.0)
            buf = b""
            req = 0
            while proc.poll() is None:
                req += 1
                for prop in ("time-pos", "duration"):
                    try:
                        s.sendall(json.dumps({"command": ["get_property", prop],
                                              "request_id": f"{prop}:{req}"}).encode() + b"\n")
                    except OSError:
                        break
                t_end = time.monotonic() + 1.0
                while time.monotonic() < t_end:
                    try:
                        chunk = s.recv(65536)
                    except socket.timeout:
                        break
                    except OSError:
                        chunk = b""
                    if not chunk:
                        break
                    buf += chunk
                    *lines, buf = buf.split(b"\n")
                    for line in lines:
                        try:
                            msg = json.loads(line)
                        except ValueError:
                            continue
                        rid = str(msg.get("request_id", ""))
                        if rid.startswith("time-pos:") and isinstance(msg.get("data"), (int, float)):
                            pos = float(msg["data"])
                        elif rid.startswith("duration:") and isinstance(msg.get("data"), (int, float)):
                            dur = float(msg["data"])
                        elif msg.get("event") == "end-file":
                            end_reason = msg.get("reason")
                on_progress(pos, dur)
            s.close()
        code = proc.wait()
        finished = end_reason == "eof"
        # mpv exit codes: 0 = quit/end, 1 = init error, 2 = file unplayable,
        # 3 = some files failed, 4 = signal (e.g. killed by stop()).
        error = end_reason == "error" or code in (1, 2, 3)
        log.info("mpv exited code=%s reason=%s pos=%s dur=%s", code, end_reason, pos, dur)
        with self._lock:
            self._proc = None
        on_done(PlaybackResult(position=pos, duration=dur, finished=finished, error=error))
