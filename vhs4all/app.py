"""Qt/QML front end. All logic the UI needs goes through the Backend object;
library, resume, player and tv modules know nothing about Qt."""
from __future__ import annotations

import argparse
import json
import logging
import random
import sys
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from . import config as config_mod
from .chapters import chapter_at, fmt_time
from .library import Movie, scan_movies, scan_photos
from .player import MpvPlayer, PlaybackResult
from .resume import ResumeStore
from .tv import make_tv

log = logging.getLogger("vhs4all")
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

    def __init__(self, cfg: config_mod.Config):
        super().__init__()
        self.cfg = cfg
        self.resume = ResumeStore(cfg.state_dir)
        self.player = MpvPlayer(cfg.mpv_binary, cfg.mpv_config_dir, cfg.hwdec, cfg.mpv_extra_args)
        self.tv = make_tv(cfg)
        self._movies: list[Movie] = []
        self._photos: list[str] = []
        self._drive_ok = False
        self._playing: Movie | None = None
        self._last_saved = 0.0
        self._on_cable = False
        self._playbackDone.connect(self._finish_playback)
        self._progress.connect(self._save_progress)

        # Re-check the drive every few seconds while it is missing.
        self._drive_timer = QTimer(self, interval=5000, timeout=self._poll_drive)
        self.rescan()
        self._drive_timer.start()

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

    @Property(int, constant=True)
    def slideSeconds(self):
        return max(2, self.cfg.slideshow_seconds)

    # --- actions --------------------------------------------------------

    def _drive_present(self) -> bool:
        # The mount point can exist while the drive is unplugged, so look for
        # the Movies/Photos folders, not just the root.
        return self.cfg.movies_dir.is_dir() or self.cfg.photos_dir.is_dir()

    @Slot()
    def rescan(self):
        ok = self._drive_present()
        if ok != self._drive_ok:
            self._drive_ok = ok
            self.driveChanged.emit()
        self._movies = scan_movies(self.cfg.movies_dir) if ok else []
        photos = [QUrl.fromLocalFile(str(p)).toString() for p in scan_photos(self.cfg.photos_dir)] if ok else []
        if self.cfg.slideshow_shuffle:
            random.shuffle(photos)
        self._photos = photos
        log.info("Library: %d movies, %d photos (drive ok=%s)", len(self._movies), len(photos), ok)
        self.moviesChanged.emit()
        self.photosChanged.emit()

    def _poll_drive(self):
        if self._playing is None and self._drive_present() != self._drive_ok:
            self.rescan()

    @Slot(int, result="QVariantMap")
    def tape(self, index: int):
        """Everything the tape screen shows: resume point and the list of events."""
        if not (0 <= index < len(self._movies)):
            return {}
        m = self._movies[index]
        pos = self.resume.get(m.key)
        at = chapter_at(m.chapters, pos) if pos else -1
        return {
            "title": m.title,
            "resume": pos,
            "resumeText": fmt_time(pos) if pos else "",
            "resumeChapter": m.chapters[at].label if at >= 0 else "",
            "resumeChapterIndex": at,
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
            f = self.cfg.state_dir / "now-playing-chapters.json"
            try:
                f.write_text(json.dumps([{"start": c.start, "title": c.label} for c in movie.chapters]),
                             encoding="utf-8")
                extra.append(f"--script-opts=vhs4all-chapters={f}")
            except OSError:
                log.exception("Could not write chapter list for mpv")
        self._playing = movie
        self._last_saved = start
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

    def _save_progress(self, pos, dur):
        # Save every ~10 s of progress so a power cut loses very little.
        if self._playing and pos is not None and abs(pos - self._last_saved) >= 10:
            self._last_saved = pos
            self.resume.save(self._playing.key, pos, dur)

    def _finish_playback(self, result: PlaybackResult):
        movie, self._playing = self._playing, None
        if movie:
            if result.error and result.position is None:
                self.message.emit("Sorry, that movie would not play.")
            else:
                self.resume.save(movie.key, result.position, result.duration, finished=result.finished)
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

    @Slot()
    def backToTv(self):
        ok = self.tv.switch_to_cable()
        self._on_cable = True
        self.onCableChanged.emit()
        if not ok:
            log.error("Switch to cable failed")

    @Slot(result=bool)
    def wake(self) -> bool:
        """Called on every key press. If we sent the TV to cable, a press on
        the movie remote brings it back to us and is otherwise swallowed."""
        if not self._on_cable:
            return False
        self.tv.switch_to_pi()
        self._on_cable = False
        self.onCableChanged.emit()
        return True

    def shutdown(self):
        if self._playing:
            self.player.stop()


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
    backend.tv.switch_to_pi()          # booted: grab the TV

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
