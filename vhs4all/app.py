"""Qt/QML front end. All logic the UI needs goes through the Backend object;
library, resume, player and tv modules know nothing about Qt."""
from __future__ import annotations

import argparse
import faulthandler
import json
import logging
import random
import os
import shutil
import tempfile
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from . import __version__, diagnostics
from . import config as config_mod
from .chapters import chapter_at, fmt_time
from .library import Movie, scan_movie_folders, scan_photos
from .diagnostics import status_rows
from .media import Prefs, auto_root, describe, find_media_folders
from .player import MpvPlayer, PlaybackResult
from . import remote as remote_mod
from . import cecwatch
from .eventlog import EventLog, uptime
from .resume import ResumeStore
from .tv import make_tv, tv_port_rows
from .wifi import make_wifi, valid_ssid

log = logging.getLogger("vhs4all")
BOOT_MARK = Path(tempfile.gettempdir()) / "vhs4all-shown-at-power-on"   # /tmp: RAM on the Pi, gone at power-off
QML_DIR = Path(__file__).resolve().parent / "qml"


class Backend(QObject):
    moviesChanged = Signal()
    photosChanged = Signal()
    driveChanged = Signal()
    playingChanged = Signal()
    onCableChanged = Signal()
    message = Signal(str)                    # friendly one-line notice for the UI
    _playbackDone = Signal(object)           # worker thread -> GUI thread
    _progress = Signal(object, object)
    _bgDone = Signal(object, object)         # (callback, result): worker thread -> GUI thread
    # Settings screen
    diagnosticsChanged = Signal()
    wifiChanged = Signal()
    wifiResult = Signal(bool, str)
    mediaChanged = Signal()
    tvChanged = Signal()
    statusChanged = Signal()
    slidesChanged = Signal()
    remoteChanged = Signal()
    remoteWakeDone = Signal(bool, str)
    _remotePress = Signal(str, object)       # listener thread -> GUI thread

    def __init__(self, cfg: config_mod.Config):
        super().__init__()
        self.cfg = cfg
        self.resume = ResumeStore(cfg.state_dir)
        self.player = MpvPlayer(cfg.mpv_binary, cfg.mpv_config_dir, cfg.hwdec, cfg.mpv_extra_args)
        self.tv = make_tv(cfg)
        self.events = EventLog(cfg.state_dir)
        self._movies: list[Movie] = []
        self._photos: list[str] = []
        self._drive_ok = False
        self._playing: Movie | None = None
        self._last_saved = 0.0
        self._last_pos: float | None = None
        self._marked = False                     # this movie is recorded as the last played
        self._last_write = 0.0
        self._on_cable = False
        self._playbackDone.connect(self._finish_playback)
        self._progress.connect(self._save_progress)
        self._bgDone.connect(lambda cb, result: cb(result))
        self._started = time.time()
        self._screen = "home"

        # Settings screen state
        self.wifi = make_wifi(cfg.wifi_backend)
        self.prefs = Prefs(cfg.state_dir)
        port = self.prefs.get("tv_port")            # Settings > Back to TV beats config.toml
        if isinstance(port, int) and 1 <= port <= 15:
            self.tv.set_cable_port(port)
        self._tv_devices: list = []
        self._tv_busy = False
        self._tv_scanned = False
        self.configured_root = cfg.media_root       # from config.toml or --media
        self._diag: list[dict] = []
        self._diag_summary = ("", "")
        self._diag_busy = False
        self._wifi_nets: list[dict] = []
        self._wifi_status: dict = {}
        self._wifi_busy = ""                         # "", "scan" or "connect"
        self._media_choices: list[dict] = []
        self._media_busy = False
        self._resolve_media_root()
        log.info("Wi-Fi: %s", self.wifi.name)

        # Remote buttons (Settings > Remote buttons). Standard buttons = the kernel keymap
        # files, untouched. Taught buttons are put back at start and on every receiver
        # plugged in later (checked every 5 s; reading a folder, no SD writes).
        self.remote_mock = cfg.tv_backend == "mock"
        if self.remote_mock:          # dev VM: a pretend receiver fed by keyboard keys
            fake = remote_mod.Receiver("rc-test", "ir", "test", "test mode: keyboard keys", Path("/dev/null"))
            self.remote = remote_mod.Remote(self.prefs, find=lambda: [fake], apply_one=lambda rx, m, muted=False: True)
        else:
            self.remote = remote_mod.Remote(self.prefs)
        self._receivers: list = []
        self._learner: remote_mod.Learner | None = None
        self._listener = remote_mod.Listener(lambda kind, sc: self._remotePress.emit(kind, sc))
        self._remotePress.connect(self._remote_pressed)
        self._learn_timer = QTimer(self, interval=250, timeout=self._learn_tick)
        self._remote_timer = QTimer(self, interval=5000, timeout=self._remote_poll)
        self._remote_poll()
        self._remote_timer.start()
        # IR only while this box is the TV input on screen (vhs4all/cecwatch.py says which).
        self._wake_learn = (0.0, 0.0)      # (ignore presses before, give up at) while teaching it
        self._screen_state: dict = {}
        self._trust_after = 0.0          # a CEC button proved we're on screen: ignore older "not"
        self._freeze_file = None
        if not self.remote_mock:
            self._start_freeze_guard()
            self._listener.start()       # raw presses: the wake button, and proof we're on screen
            self._screen_timer = QTimer(self, interval=1000, timeout=self._check_screen)
            self._screen_timer.start()

        # Proof of life for SSH checks (python3 -m vhs4all.diagnostics): written from
        # the UI thread, so it stops if the UI ever freezes.
        self._heartbeat = QTimer(self, interval=30000, timeout=self._beat)
        self._heartbeat.start()
        self._beat()

        # Re-check the drive every few seconds while it is missing.
        self._last_mount = self._mount_id()
        self._drive_timer = QTimer(self, interval=5000, timeout=self._poll_drive)
        self.rescan()
        self._drive_timer.start()

        # Home screen status strip (Wi-Fi, Internet, movie drive): something to
        # read out over the phone. Checked every minute, never during a movie.
        self._status = {"wifi": None, "internet": None, "drive": None, "remote": None}
        self._status_started = 0.0          # when the running check began; 0 = none running
        self._status_timer = QTimer(self, interval=60000, timeout=self.refreshStatus)
        self._status_timer.start()
        self._status_retry = QTimer(self, interval=15000, singleShot=True, timeout=self.refreshStatus)
        QTimer.singleShot(3000, self.refreshStatus)

    # --- properties for QML ---------------------------------------------

    @Property("QVariantList", notify=moviesChanged)
    def movies(self):
        out = []
        for m in self._movies:
            pos = self.resume.get(m.key)
            dur = self.resume.duration(m.key)
            parts = []
            years = sorted({c.year for c in m.chapters if c.year})
            if years:
                parts.append(str(years[0]) if len(years) == 1 else f"{years[0]}\u2013{years[-1]}")
            elif m.year and str(m.year) not in m.title:
                parts.append(str(m.year))
            if m.chapters:
                parts.append(f"{len(m.chapters)} events")
            if pos:
                parts.append(f"stopped at {fmt_time(pos)}" + (f" of {fmt_time(dur)}" if dur else ""))
            sub = "   ·   ".join(parts)
            out.append({
                "title": m.title,
                "subtitle": sub,
                "thumb": QUrl.fromLocalFile(str(m.thumb)).toString() if m.thumb else "",
                "hasResume": pos > 0,
                "resumeText": fmt_time(pos) if pos else "",
                "chapterCount": len(m.chapters),
                "lastPlayed": m.key == self.resume.last_played,
            })
        return out

    @Property("QVariantList", notify=photosChanged)
    def photos(self):
        return self._photos

    @Property(bool, notify=driveChanged)
    def driveOk(self):
        return self._drive_ok

    @Property(bool, notify=playingChanged)
    def playing(self):
        return self._playing is not None

    @Property(bool, notify=onCableChanged)
    def onCable(self):
        return self._on_cable

    @Property(bool, constant=True)
    def mockTv(self):
        return self.tv.is_mock

    @Property(int, notify=slidesChanged)
    def slideSeconds(self):
        """Seconds per photo: Settings > Slideshow beats config.toml."""
        chosen = self.prefs.get("slide_seconds")
        if isinstance(chosen, int) and 2 <= chosen <= 300:
            return chosen
        return max(2, self.cfg.slideshow_seconds)

    @Property(int, constant=True)
    def slideDefault(self):
        return max(2, self.cfg.slideshow_seconds)

    @Slot(int)
    def setSlideSeconds(self, seconds: int):
        if 2 <= seconds <= 300:
            self.prefs.set("slide_seconds", seconds)
            self.slidesChanged.emit()

    # --- actions --------------------------------------------------------

    # If the UI thread freezes, no remote button works and only pulling the plug would help.
    # So: no heartbeat for this long -> Python writes where it hung to freeze.txt and exits,
    # and systemd starts the app again (Restart=always). The timer is a C thread inside
    # Python, so it works even when every Python thread is stuck.
    FREEZE_SECONDS = 180

    def _start_freeze_guard(self):
        path = Path(self.cfg.state_dir) / "freeze.txt"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size:
                self.events.add("the app had frozen earlier and was restarted: see freeze.old.txt", urgent=True)
                os.replace(path, path.with_name("freeze.old.txt"))
            self._freeze_file = open(path, "w", encoding="utf-8")
        except OSError as e:
            log.warning("Freeze guard off: %s", e)

    def _beat(self):
        if self._freeze_file:
            faulthandler.dump_traceback_later(self.FREEZE_SECONDS, exit=True, file=self._freeze_file)
        diagnostics.write_heartbeat({"screen": self._screen, "playing": self._playing is not None,
                                     "media": str(self.cfg.media_root), "drive_ok": self._drive_ok})

    @Slot(str)
    def setScreen(self, name: str):
        self._screen = name
        if name == "home":
            self.refreshStatus()

    # --- Home screen status strip ------------------------------------------
    @Property("QVariantList", notify=statusChanged)
    def homeStatus(self):
        return status_rows(self._status)

    @Slot()
    def refreshStatus(self):
        if self._playing is not None:
            return
        if self._status_started:
            # A dead USB drive can hang a read for good; say so instead of waiting.
            if time.time() - self._status_started > 30 and self._status["drive"] != "stuck":
                self._status["drive"] = "stuck"
                self.statusChanged.emit()
            return
        self._status_started = time.time()
        folders = (*self.cfg.movies_dirs, self.cfg.photos_dir)
        installed = shutil.which("tailscale") is not None

        def check():
            try:
                wifi = bool(self.wifi.status().connected)
            except Exception:
                wifi = False
            return {"wifi": wifi,
                    "internet": diagnostics.internet_ok(),
                    "remote": (diagnostics.tailscale()[1] == "ok") if installed else None,
                    "drive": diagnostics.drive_check(folders)}
        self._bg(check, self._status_done)

    def _status_done(self, result):
        self._status_started = 0.0
        if not isinstance(result, Exception) and result != self._status:
            if result["drive"] == "error":
                log.warning("Movie drive check: read error")
            self._status = result
            self.statusChanged.emit()
        # Something is red (often just after power-on, before Wi-Fi has connected):
        # look again in 15 s instead of leaving it red for a whole minute.
        if isinstance(result, Exception) or any(
                v is False or v in ("missing", "error") for v in result.values()):
            self._status_retry.start()

    def _bg(self, fn, done):
        """Run fn() on a worker thread, then done(result) back on the UI thread."""
        def work():
            try:
                result = fn()
            except Exception as e:          # report, never crash the kiosk
                log.exception("Background task failed")
                result = e
            self._bgDone.emit(done, result)
        threading.Thread(target=work, daemon=True).start()

    def _resolve_media_root(self) -> None:
        chosen = self.prefs.get("media_root")
        if chosen:
            root = Path(chosen)
        else:
            root = auto_root(self.configured_root, self.cfg.movies_subdir, self.cfg.photos_subdir)
        if root != self.cfg.media_root:
            log.info("Media folder: %s (%s)", root, "chosen in Settings" if chosen else "automatic")
        self.cfg.media_root = root

    def _drive_present(self) -> bool:
        # The mount point can exist while the drive is unplugged, so look for
        # the Movies/Photos folders, not just the root.
        return self.cfg.movies_dir.is_dir() or self.cfg.photos_dir.is_dir()

    @Slot()
    def rescan(self):
        if not self._drive_present():
            self._resolve_media_root()      # automatic mode: the drive may have shown up somewhere else
        ok = self._drive_present()
        if ok != self._drive_ok:
            self._drive_ok = ok
            self.driveChanged.emit()
        self._movies = scan_movie_folders(self.cfg.movies_dirs) if ok else []
        photos = [QUrl.fromLocalFile(str(p)).toString() for p in scan_photos(self.cfg.photos_dir)] if ok else []
        if self.cfg.slideshow_shuffle:
            random.shuffle(photos)
        self._photos = photos
        log.info("Library: %d movies, %d photos (drive ok=%s)", len(self._movies), len(photos), ok)
        self.moviesChanged.emit()
        self.photosChanged.emit()

    def _poll_drive(self):
        if self._playing is not None:
            return
        if not self._drive_ok and not self.prefs.get("media_root"):
            self._resolve_media_root()
        mount = self._mount_id()
        if self._drive_present() != self._drive_ok or mount != self._last_mount:
            # Also when a different drive was mounted over the same folder (USB drive
            # plugged in over the sample folder, or swapped for another drive).
            self._last_mount = mount
            self.rescan()

    def _mount_id(self):
        try:
            return self.cfg.media_root.stat().st_dev
        except OSError:
            return None

    @Slot(int, result="QVariantMap")
    def tape(self, index: int):
        """Everything the tape screen shows: resume point and the list of events."""
        if not (0 <= index < len(self._movies)):
            return {}
        m = self._movies[index]
        pos = self.resume.get(m.key)
        at = chapter_at(m.chapters, pos) if pos else -1
        played = self.resume.last_position(m.key)
        return {
            "title": m.title,
            "resume": pos,
            "resumeText": fmt_time(pos) if pos else "",
            "resumeChapter": m.chapters[at].label if at >= 0 else "",
            "resumeChapterIndex": at,
            "lastPlayedChapter": chapter_at(m.chapters, played) if played is not None else -1,
            "chapters": [{"start": c.start, "time": fmt_time(c.start), "title": c.title, "date": c.date}
                         for c in m.chapters],
            "hasDates": any(c.date for c in m.chapters),
        }

    @Slot(int, bool)
    def play(self, index: int, from_start: bool):
        if 0 <= index < len(self._movies):
            self.playAt(index, 0.0 if from_start else self.resume.get(self._movies[index].key))

    @Slot(int, float)
    def playAt(self, index: int, start: float):
        if self._playing is not None or not (0 <= index < len(self._movies)):
            return
        movie = self._movies[index]
        if not movie.path.is_file():
            self.message.emit("That movie can't be found. Is the movie drive plugged in?")
            self.rescan()
            return
        extra = []
        if movie.chapters:
            # The mpv script (config/mpv/scripts/vhs4all.lua) reads this to show event
            # names and to jump between events with Up/Down.
            # In RAM (/run/user or /tmp, both tmpfs on the Pi), not on the SD card.
            f = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / "vhs4all-now-playing-chapters.json"
            try:
                f.write_text(json.dumps([{"start": c.start, "title": c.label} for c in movie.chapters]),
                             encoding="utf-8")
                extra.append(f"--script-opts=vhs4all-chapters={f}")
            except OSError:
                log.exception("Could not write chapter list for mpv")
        self._playing = movie
        self._last_saved = start
        self._last_pos = None
        self._marked = False
        self._last_write = time.monotonic()
        self.playingChanged.emit()
        try:
            self.player.play(movie.path, start,
                             on_progress=lambda p, d: self._progress.emit(p, d),
                             on_done=lambda r: self._playbackDone.emit(r),
                             extra=extra)
        except Exception:
            log.exception("Could not start mpv")
            self._playing = None
            self.playingChanged.emit()
            self.message.emit("Sorry, the movie player would not start.")

    SAVE_EVERY = 60.0      # seconds between resume-point writes while a movie plays

    def _save_progress(self, pos, dur):
        """The position lives in memory; it goes to the SD card once a minute of
        playing, once when the movie is paused (position stops moving), and when
        it stops. A power cut loses at most about a minute, and an evening of
        movies costs a few dozen small writes instead of hundreds."""
        if not self._playing or pos is None:
            return
        if not self._marked:                     # it really plays: mark it in the list
            self._marked = True
            self._mark_played(self._playing, pos)
        moved = abs(pos - self._last_saved)
        paused = self._last_pos is not None and abs(pos - self._last_pos) < 0.05
        self._last_pos = pos
        due = time.monotonic() - self._last_write >= self.SAVE_EVERY
        if (due and moved >= 10) or (paused and moved >= 1):
            self._last_saved = pos
            self._last_write = time.monotonic()
            self.resume.save(self._playing.key, pos, dur)
            self._mark_played(self._playing, pos)

    def _mark_played(self, movie: Movie, pos: float) -> None:
        """For the "last played" marks. Never lets a failed write disturb the movie."""
        try:
            self.resume.set_played(movie.key, pos)
        except OSError:
            log.exception("Could not save the last-played mark")

    def _finish_playback(self, result: PlaybackResult):
        movie, self._playing = self._playing, None
        if movie:
            if result.error and result.position is None:
                self.message.emit("Sorry, that movie would not play.")
            else:
                self.resume.save(movie.key, result.position, result.duration, finished=result.finished)
                if result.position is not None:
                    self._mark_played(movie, result.position)
        self.moviesChanged.emit()
        self.playingChanged.emit()

    @Slot(str)
    def forwardKey(self, action: str):
        """If the window manager left keyboard focus on the menu while mpv plays,
        pass the remote's buttons on to mpv so they still work."""
        key = {"up": "UP", "down": "DOWN", "left": "LEFT", "right": "RIGHT",
               "ok": "ENTER", "back": "ESC"}.get(action)
        if key:
            self.player.send_key(key)

    @Slot(result=float)
    def msec(self) -> float:
        """Milliseconds that only ever go forward, for timing button presses."""
        return time.monotonic() * 1000

    @Slot()
    def backToTv(self):
        self.events.add(f"Back to TV: HDMI {self.tv.cable_port}")
        ok = self.tv.switch_to_cable()
        self._on_cable = True
        self.onCableChanged.emit()
        if not ok:
            self.events.add("Back to TV FAILED", urgent=True)

    @Slot(result=bool)
    def wake(self) -> bool:
        """Called on every key press. If we sent the TV to cable, make sure it
        shows us again (a remote that reaches the Pi while the TV is elsewhere,
        e.g. an IR receiver). The key itself is handled as usual; there is no
        "Watching TV" screen to dismiss."""
        if not self._on_cable:
            return False
        self.bring_up("a button after Back to TV")
        self._on_cable = False
        self.onCableChanged.emit()
        return True

    WAKE_BUTTON = "Home Movies button"

    def bring_up(self, why: str) -> None:
        """Switch the TV to this box, in the background. Why and how it went are recorded,
        so that "the button did nothing" can be looked into later, even after a power cut."""
        self.events.add(f"{why}: asking the TV to show this box (it was showing: {self._showing_text()})",
                        urgent=True)
        self._bg(self.tv.switch_to_pi, lambda result: self._brought_up(why, result))

    def _brought_up(self, why: str, result) -> None:
        self.events.add(f"{why}: result: {result}", urgent=True)
        # Last resort, what pulling the plug would do: only a restart makes the kernel ask the
        # TV for its HDMI address again. It can't loop: it takes a person pressing a button and
        # a TV that answers, and after one restart there is no second (remembered on the card)
        # until a switch request has gone out again. Never during a movie.
        if self.tv.announced_ok and self.prefs.get("address_restart"):
            self.prefs.set("address_restart", None)
        if (self.tv.address_lost and why == self.WAKE_BUTTON and not self._playing
                and not self.prefs.get("address_restart")):
            try:
                self.prefs.set("address_restart", True)
            except OSError as e:
                log.error("Not restarting, can't remember it: %s", e)
                return
            self.events.add("restarting the device to get the HDMI address back", urgent=True)
            self.events.flush()
            answer = self.restartDevice()
            if not answer["ok"]:
                self.events.add(f"could not restart: {answer['message']}", urgent=True)

    def started(self) -> None:
        """The box was just plugged in: show it on the TV, once. If only the app restarted
        (crash, freeze, update) leave the TV alone: they may be watching something else."""
        self.events.add(f"app started, version {_installed_version()}", urgent=True)
        first = uptime() < 300 and not BOOT_MARK.exists()
        try:
            BOOT_MARK.touch()
        except OSError:
            pass
        if first or self.tv.is_mock:
            self.bring_up("power-on")

    def _showing_text(self) -> str:
        st = self._screen_state
        return {True: "this box", False: "another input"}.get(st.get("on_screen"), "not known") \
            + (f", {st['active']}" if st.get("active") else "")

    # --- settings screen ------------------------------------------------------

    @Property(str, constant=True)
    def appVersion(self):
        return __version__

    @Property("QVariantList", constant=True)
    def unlockCode(self):
        return list(self.cfg.unlock_code)

    @Property(bool, constant=True)
    def wifiMock(self):
        return self.wifi.is_mock

    # Status page
    @Property("QVariantList", notify=diagnosticsChanged)
    def diagnostics(self):
        return self._diag

    @Property(str, notify=diagnosticsChanged)
    def diagnosticsSummary(self):
        return self._diag_summary[0]

    @Property(str, notify=diagnosticsChanged)
    def diagnosticsStatus(self):
        return self._diag_summary[1]

    @Property(bool, notify=diagnosticsChanged)
    def diagnosticsBusy(self):
        return self._diag_busy

    def _tv_name(self) -> str:
        return "Test mode (no TV control)" if self.tv.is_mock else f"HDMI-CEC ({self.cfg.cec_device})"

    @Slot()
    def refreshDiagnostics(self):
        if self._diag_busy:
            return
        self._diag_busy = True
        self.diagnosticsChanged.emit()
        root = self.cfg.media_root
        mode = "chosen in Settings" if self.prefs.get("media_root") else "automatic"
        sub = (self.cfg.movies_subdir, self.cfg.photos_subdir)
        self._bg(lambda: diagnostics.collect(self.cfg, self.wifi, describe(root, *sub), mode,
                                             self._tv_name(), self._started),
                 self._diagnostics_done)

    def _diagnostics_done(self, facts):
        self._diag_busy = False
        if isinstance(facts, Exception):
            self._diag = [{"section": "Problem", "label": "Status", "value": str(facts), "status": "bad"}]
            self._diag_summary = ("Could not read the status", "bad")
        else:
            pressed = self.events.last(self.WAKE_BUTTON)
            facts.append(diagnostics.Fact("Health", "Home Movies button", pressed or "Not pressed yet"))
            self._diag = [vars(f) for f in facts]
            self._diag_summary = diagnostics.summary(facts)
        self.diagnosticsChanged.emit()

    # Wi-Fi page
    @Property("QVariantList", notify=wifiChanged)
    def wifiNetworks(self):
        return self._wifi_nets

    @Property("QVariantMap", notify=wifiChanged)
    def wifiStatus(self):
        return self._wifi_status

    @Property(str, notify=wifiChanged)
    def wifiBusy(self):
        return self._wifi_busy

    @Slot()
    def wifiScan(self):
        if self._wifi_busy:
            return
        self._wifi_busy = "scan"
        self.wifiChanged.emit()
        self._bg(lambda: (self.wifi.status(), self.wifi.scan()), self._wifi_scanned)

    def _wifi_scanned(self, result):
        self._wifi_busy = ""
        if isinstance(result, Exception):
            self._wifi_status = {"available": False, "connected": False, "ssid": "", "signal": 0,
                                 "note": "Wi-Fi could not be read."}
            self._wifi_nets = []
        else:
            st, nets = result
            self._wifi_status = vars(st)
            self._wifi_nets = [vars(n) for n in nets]
        self.wifiChanged.emit()

    @Slot(str, str, bool)
    def wifiConnect(self, ssid: str, password: str, hidden: bool):
        if self._wifi_busy:
            return
        if not valid_ssid(ssid):
            self.wifiResult.emit(False, "That network name doesn't look right.")
            return
        self._wifi_busy = "connect"
        self.wifiChanged.emit()
        self._bg(lambda: self.wifi.connect(ssid, password, hidden), self._wifi_connected)

    def _wifi_connected(self, result):
        self._wifi_busy = ""
        self.wifiChanged.emit()
        if isinstance(result, Exception):
            self.events.add("Wi-Fi: join FAILED: unexpected error", urgent=True)
            self.wifiResult.emit(False, "Could not connect (unexpected error).")
        else:
            self.events.add(f"Wi-Fi: {'joined' if result.ok else 'join FAILED'} ({result.detail or 'no details'})", urgent=True)
            self.wifiResult.emit(result.ok, result.message)
        self.wifiScan()          # refresh the list and the "connected to" line

    # Movie drive page
    @Property("QVariantList", notify=mediaChanged)
    def mediaChoices(self):
        return self._media_choices

    @Property(bool, notify=mediaChanged)
    def mediaBusy(self):
        return self._media_busy

    @Property(str, notify=mediaChanged)
    def mediaRoot(self):
        return str(self.cfg.media_root)

    @Property(bool, notify=mediaChanged)
    def mediaAuto(self):
        return not self.prefs.get("media_root")

    @Slot()
    def refreshMedia(self):
        if self._media_busy:
            return
        self._media_busy = True
        self.mediaChanged.emit()
        sub = (self.cfg.movies_subdir, self.cfg.photos_subdir)
        current, configured = self.cfg.media_root, self.configured_root

        def work():
            auto = auto_root(configured, *sub)
            found = find_media_folders(configured, *sub)
            if current not in found:
                found.insert(0, current)
            return auto, [describe(p, *sub) for p in found]
        self._bg(work, self._media_done)

    def _media_done(self, result):
        self._media_busy = False
        if isinstance(result, Exception):
            self._media_choices = []
        else:
            auto, folders = result
            chosen = self.prefs.get("media_root")
            fmt = diagnostics.human_bytes
            rows = [{"kind": "auto", "path": "", "title": "Automatic (recommended)",
                     "detail": f"Finds the movie drive by itself. Right now: {auto}",
                     "current": not chosen}]
            for f in folders:
                found = f.movies or f.photos
                rows.append({"kind": "folder", "path": str(f.path), "title": str(f.path),
                             "detail": (f"{f.movies} movies, {f.photos} photos" if found else "No Movies or Photos folder")
                                       + (f"   ·   {fmt(f.free_bytes)} free of {fmt(f.total_bytes)}" if f.total_bytes else ""),
                             "current": bool(chosen) and str(f.path) == chosen})
            rows.append({"kind": "type", "path": "", "title": "Type a folder name…",
                         "detail": "For a folder that isn't listed", "current": False})
            self._media_choices = rows
        self.mediaChanged.emit()

    @Slot(str, result="QVariantMap")
    def chooseMedia(self, path: str) -> dict:
        """"" = automatic. Returns {ok, message} for the screen."""
        path = path.strip()
        if path:
            p = Path(path).expanduser()
            if not p.is_dir():
                return {"ok": False, "message": f"There is no folder called {path}"}
            self.prefs.set("media_root", str(p))
        else:
            self.prefs.set("media_root", None)
        self._resolve_media_root()
        self.rescan()
        self.refreshMedia()
        if self._drive_ok:
            return {"ok": True, "message": f"Now using {self.cfg.media_root}\n"
                                           f"{len(self._movies)} movies, {len(self._photos)} photos."}
        return {"ok": False, "message": f"Now using {self.cfg.media_root}, but it has no Movies or Photos folder."}

    # Back to TV page
    @Property("QVariantList", notify=tvChanged)
    def tvPorts(self):
        return tv_port_rows(self._tv_devices, self.tv.cable_port, self.tv.own_port, self._tv_scanned)

    @Property(bool, notify=tvChanged)
    def tvBusy(self):
        return self._tv_busy

    @Property(int, notify=tvChanged)
    def tvPort(self):
        return self.tv.cable_port

    @Slot()
    def refreshTvPorts(self):
        """Ask every device on the TV's inputs for its name (takes ~10-20 s)."""
        if self._tv_busy:
            return
        self._tv_busy = True
        self.tvChanged.emit()
        self._bg(self.tv.scan, self._tv_scan_done)

    def _tv_scan_done(self, result):
        self._tv_busy = False
        self._tv_scanned = True
        self._tv_devices = [] if isinstance(result, Exception) else result
        self.tvChanged.emit()

    @Slot(int, result="QVariantMap")
    def chooseTvPort(self, port: int) -> dict:
        if not 1 <= port <= 15:
            return {"ok": False, "message": "That isn't an HDMI input."}
        if port == self.tv.own_port:
            return {"ok": False, "message": f"HDMI {port} is this box (Home Movies) itself."}
        self.prefs.set("tv_port", port)
        self.tv.set_cable_port(port)
        self.tvChanged.emit()
        return {"ok": True, "message": f"Back to TV now switches to HDMI {port}."}

    def shutdown(self):
        if self._learner and self._learner.active:
            self._learner.cancel()          # never leave buttons under test switched on
        self._listener.stop()
        self.tv.cancel_switch()
        faulthandler.cancel_dump_traceback_later()
        if self._playing:
            self.player.stop()
        self.events.flush()

    # --- Settings > Remote buttons ----------------------------------------------

    def _remote_poll(self):
        rxs = self.remote.poll()
        titles = [r.title for r in rxs]
        if titles != [r.title for r in self._receivers]:
            self._receivers = rxs
            self.events.add("receivers: " + (", ".join(titles) or "NONE"), urgent=not titles)
            self.remoteChanged.emit()

    @Property("QVariantMap", notify=remoteChanged)
    def remoteInfo(self):
        return {"standard": self.remote.standard,
                "receivers": [r.title for r in self._receivers],
                "mock": self.remote_mock}

    @Property(bool, notify=remoteChanged)
    def remoteLearning(self):
        return bool(self._learner and self._learner.active)

    @Property("QVariantMap", notify=remoteChanged)
    def remoteLearn(self):
        ln = self._learner
        if ln is None:
            return {"phase": ""}
        now = time.monotonic()
        total = len(remote_mod.ACTIONS) if ln.phase == "teach" else len(ln.order)
        return {"phase": ln.phase, "action": ln.action,
                "label": remote_mod.LABELS.get(ln.action, ""),
                "step": ln.step, "total": total, "note": ln.note,
                "seconds": ln.seconds_left(now),
                "taught": [remote_mod.LABELS[a].split()[0] for a in remote_mod.ACTIONS if a in ln.taught]}

    @Slot()
    def remoteTeach(self):
        if self._learner and self._learner.active:
            return
        self._learner = self.remote.learner()
        self._learner.start(time.monotonic())
        log.info("Remote: teaching new buttons")
        if self.remote.muted:
            self.remote.set_muted(False)     # teaching happens on screen
        self._learn_timer.start()
        self.remoteChanged.emit()

    @Slot()
    def remoteCancel(self):
        if self._wake_learn[1]:
            self._wake_end(False, "Nothing was changed.")
        if self._learner and self._learner.active:
            self._learner.cancel()
            self._learn_end()

    @Property(bool, notify=remoteChanged)
    def remoteWakeLearning(self):
        return bool(self._wake_learn[1])

    @Slot(int)
    def remoteTestPress(self, code: int):
        """Dev VM only: a keyboard key stands in for a remote button."""
        if self.remote_mock and code and self._wake_learn[1]:
            self._wake_pressed("ir", code)
            return
        if self.remote_mock and code:
            self._remote_pressed("ir", code)

    def _check_screen(self):
        st = cecwatch.read_state()
        if not self._listener.running:
            self.events.add("the remote listener had stopped; started again", urgent=True)
            self._listener.start()
        if st != self._screen_state:
            old, self._screen_state = self._screen_state, st
            if (st.get("active"), st.get("own")) != (old.get("active"), old.get("own")):
                self.events.add(f"TV shows: {self._showing_text()} (this box is {st.get('own')})")
            # (not at app start: that would be an old one, from before)
            if old and st.get("standby") and st.get("standby") != old.get("standby"):
                self.events.add("TV turned off")
            self.remoteChanged.emit()
        hidden = (self.cfg.remote_ir_only_on_screen and st.get("on_screen") is False
                  and float(st.get("time") or 0) > self._trust_after
                  and not (self._learner and self._learner.active))
        if hidden != self.remote.muted:
            self.remote.set_muted(hidden)
            self.remoteChanged.emit()

    @Property(str, notify=remoteChanged)
    def tvShowing(self):
        on = self._screen_state.get("on_screen")
        if self.remote_mock or not self._screen_state:
            return ""
        if self.remote.muted:
            return "another input (IR remote ignored until this box is back on screen)"
        return {True: "this box", False: "another input", None: "not known yet"}.get(on, "")

    def _remote_pressed(self, kind: str, scancode: int):
        if kind == "cec" and self.remote.muted:
            # The TV only passes its remote's buttons to the input it shows: we're on screen.
            self._trust_after = time.time()
            self.remote.set_muted(False)
            self.remoteChanged.emit()
        if self._wake_learn[1]:
            self._wake_pressed(kind, int(scancode))
            return
        teaching = self._learner and self._learner.active
        if not teaching and remote_mod.Button(kind, int(scancode)) in self.wake_buttons():
            # Always, even if we believe we are on screen already: that belief can be wrong
            # (see cecwatch.py), and asking again does no harm when it's right.
            self._trust_after = time.time()
            self.remote.set_muted(False)
            self._on_cable = False
            self.onCableChanged.emit()
            self.bring_up(self.WAKE_BUTTON)
            self.remoteChanged.emit()
            return
        ln = self._learner
        if not (ln and ln.active):
            return
        ln.press(kind, int(scancode), time.monotonic())
        if not ln.active:
            self._learn_end()
        self.remoteChanged.emit()

    def _learn_tick(self):
        if self._wake_learn[1]:
            if time.monotonic() >= self._wake_learn[1]:
                self._wake_end(False, "No button was pressed for a while.\nNothing was changed.")
            else:
                self.remoteChanged.emit()
            return
        ln = self._learner
        if ln is None:
            self._learn_timer.stop()
            return
        ln.tick(time.monotonic())
        if not ln.active:
            self._learn_end()
        self.remoteChanged.emit()           # the countdown

    def _learn_end(self):
        self._learn_timer.stop()
        log.info("Remote: teaching ended: %s", self._learner.phase if self._learner else "?")
        self.remoteChanged.emit()

    # The "go to Home Movies" button: switches the TV to this box from any input.
    def wake_buttons(self) -> set:
        found = {b for b in map(remote_mod.parse_button, self.cfg.remote_wake_buttons) if b}
        taught = remote_mod.parse_button(self.prefs.get("remote_wake") or "")
        return found | ({taught} if taught else set())

    @Property(str, notify=remoteChanged)
    def remoteWake(self):
        b = remote_mod.parse_button(self.prefs.get("remote_wake") or "")
        return f"taught ({b.kind} 0x{b.scancode:x})" if b else "not taught yet"

    @Property(int, notify=remoteChanged)
    def remoteWakeSeconds(self):
        return max(0, int(self._wake_learn[1] - time.monotonic() + 0.999)) if self._wake_learn[1] else 0

    @Slot()
    def remoteTeachWake(self):
        if self._learner and self._learner.active:
            return
        now = time.monotonic()
        self._wake_learn = (now + remote_mod.SETTLE, now + remote_mod.STEP_SECONDS)
        if self.remote.muted:
            self.remote.set_muted(False)
        self._learn_timer.start()
        self.remoteChanged.emit()

    def _wake_pressed(self, kind: str, scancode: int):
        if self.remote_mock:
            kind = "ir"
        if time.monotonic() < self._wake_learn[0] or kind != "ir":
            return              # the OK that opened this, or the TV passing a button on
        b = remote_mod.Button(kind, scancode)
        taken = next((a for a, x in self.remote.mapping.items() if x == b), None)
        if taken:
            self._wake_end(False, f"That button is already {remote_mod.LABELS[taken].split()[0]}.\nNothing was changed.")
            return
        self.prefs.set("remote_wake", f"{b.kind}:0x{b.scancode:x}")
        log.info("Remote: wake button taught: %s:0x%x", b.kind, b.scancode)
        self._wake_end(True, "Saved. From any TV input, that button now brings up Home Movies.")

    def _wake_end(self, ok: bool, message: str):
        self._wake_learn = (0.0, 0.0)
        if not (self._learner and self._learner.active):
            self._learn_timer.stop()
        self.remoteChanged.emit()
        self.remoteWakeDone.emit(ok, message)

    @Slot()
    def remoteForgetWake(self):
        self.prefs.set("remote_wake", None)
        self.remoteChanged.emit()

    @Slot(result="QVariantMap")
    def remoteReset(self):
        if self._learner and self._learner.active:
            return {"ok": False, "message": "Busy teaching buttons."}
        was = self.remote.standard
        ok = self.remote.reset()
        self.remoteChanged.emit()
        if not ok:
            return {"ok": False, "message": "Could not set the buttons back.\nRestart the whole device to finish."}
        return {"ok": True, "message": "The standard buttons are back." if not was
                else "The standard buttons are already in use."}

    # --- Settings > Restart -------------------------------------------------
    @Slot()
    def restartApp(self):
        """Quit with a non-zero code: on the Pi the kiosk service starts the app
        again within a few seconds (Restart=always). In the dev VM it just quits."""
        log.warning("Restart app requested from Settings")
        self.shutdown()
        QTimer.singleShot(300, lambda: QGuiApplication.exit(75))

    @Slot(result="QVariantMap")
    def restartDevice(self):
        """Reboot the Pi. logind lets the user of the active seat (the kiosk on
        the TV) reboot without a password, so no extra permission is needed."""
        log.warning("Restart device requested from Settings")
        if self.cfg.tv_backend == "mock":     # dev VM: never reboot the developer's machine
            return {"ok": False, "message": "Test mode: the device restart is only pretended here."}
        try:
            r = subprocess.run(["systemctl", "reboot"], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as e:
            return {"ok": False, "message": f"Could not restart: {e}"}
        if r.returncode != 0:
            log.error("systemctl reboot failed: %s", r.stderr.strip())
            return {"ok": False, "message": "Could not restart the device.\nUnplug it for 10 seconds instead."}
        self.shutdown()
        return {"ok": True, "message": "Restarting…\nHome Movies will be back in about a minute."}

    @Slot(result="QVariantMap")
    def powerOff(self):
        """Shut the Pi down cleanly (Settings > Restart > Turn off), so it can be unplugged."""
        log.warning("Power off requested from Settings")
        if self.cfg.tv_backend == "mock":
            return {"ok": False, "message": "Test mode: turning off is only pretended here."}
        try:
            r = subprocess.run(["systemctl", "poweroff"], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as e:
            return {"ok": False, "message": f"Could not turn off: {e}"}
        if r.returncode != 0:
            log.error("systemctl poweroff failed: %s", r.stderr.strip())
            return {"ok": False, "message": "Could not turn off the device.\nPress the small button on it instead."}
        self.shutdown()
        return {"ok": True, "message": "Turning off…\nWait 15 seconds, then it is safe to unplug."}


def _installed_version() -> str:
    try:
        return (config_mod.REPO_DIR / "VERSION").read_text(encoding="utf-8").strip() or __version__
    except OSError:
        return __version__


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vhs4all")
    ap.add_argument("--config", help="path to config.toml")
    ap.add_argument("--windowed", action="store_true", help="run in a 1280x720 window (dev)")
    ap.add_argument("--media", help="override media root folder")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = config_mod.load(args.config)
    if args.media:
        cfg.media_root = Path(args.media).expanduser()
    if args.windowed:
        cfg.fullscreen = False
    log.info("Config: %s (media %s, tv %s)", cfg.source_path or "defaults", cfg.media_root, cfg.tv_backend)

    app = QGuiApplication(sys.argv[:1])
    app.setApplicationName("VHS4all")
    if cfg.fullscreen:
        app.setOverrideCursor(Qt.BlankCursor)

    backend = Backend(cfg)
    backend.tv.setup()
    backend.started()

    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backend", backend)
    engine.rootContext().setContextProperty("startFullscreen", cfg.fullscreen)
    engine.rootContext().setContextProperty("uiScale", cfg.ui_scale)
    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    if not engine.rootObjects():
        log.error("QML failed to load")
        return 1
    app.aboutToQuit.connect(backend.shutdown)
    code = app.exec()
    # Tear the QML down before the backend it binds to; otherwise every binding
    # re-evaluates against a deleted backend on exit ("Cannot read property ... of null").
    del engine
    return code
