# VHS4all app

A Raspberry Pi appliance that plays digitized home movies (VHS transfers) and a photo slideshow
on a TV, for people with little or no tech background. Everything works with **arrows, OK and
Back** on a simple remote. It boots straight into a few giant tiles, survives power cuts, and
"Back" always gets you home.

![Home screen](docs/screens/home.png)

Status: early. The menu, playback with resume, and slideshow work on Debian 13 (x86 VM).
Raspberry Pi 5 bring-up, HDMI-CEC input switching and a scripted OS build come next.

## Run it (dev VM)

```bash
scripts/dev-setup-debian.sh            # once: apt packages (+ pip fallback for PySide6)
tools/make_sample_media.sh             # once: fake movie drive in ~/vhs4all-media
python3 -m vhs4all --windowed --media ~/vhs4all-media     # 1280x720 window
scripts/run-kiosk.sh --media ~/vhs4all-media              # inside cage, like the Pi
python3 -m pytest -q tests             # unit tests
```

Keys stand in for the remote: **arrows**, **Enter** = OK, **Esc / Backspace** = Back.

| Screen | Up/Down | Left/Right | OK | Back |
|---|---|---|---|---|
| Home (3 tiles) | – | move | open | first tile |
| Home Movies list | move | – | play (asks *Keep watching / Start over* if stopped part-way) | home |
| Playing (mpv) | – | 30 s back / forward | pause / play | stop, save place, back to list |
| Photos | – | previous / next | pause | home |
| "Watching TV" | any button: switch the TV back to the Pi, go home | | | |

## How it fits together

```
vhs4all/
  app.py        Qt/QML front end + Backend object (the only Qt-aware Python)
  qml/          Main (key routing) · Home · MovieList · Slideshow · MessageScreen · Theme
  library.py    finds movies/photos, titles from "YYYY - Title" names or Movies/library.json
  resume.py     resume points, atomic JSON writes (power-cut safe)
  player.py     runs mpv as a child process, polls position over mpv's IPC socket
  tv.py         TvControl: MockTv (VM) / CecTv (Pi, cec-ctl; untested on the Samsung)
config/
  config.example.toml
  mpv/          mpv.conf, input.conf (remote keys during playback), scripts/vhs4all.lua (big "Paused")
scripts/        dev-setup-debian.sh, run-kiosk.sh
deploy/         vhs4all-kiosk.service (draft systemd unit: boot to cage on tty1)
tools/          make_sample_media.sh, make_thumbnails.py (run on the PC)
tests/          pytest for library + resume rules
```

**Why Qt/QML + mpv (and not a Chromium kiosk):** native app, quick to start, low memory, nothing
browser-shaped to go wrong after a power cut (restore bubbles, update nags, GPU blocklists), and Qt's
key handling maps straight onto a remote. mpv runs as a *separate process* so a bad file or decoder
crash can never take the menu down; the menu just comes back. `library`, `resume`, `player` and `tv`
have no Qt in them, so swapping the front end for a web UI later means rewriting only `app.py` + `qml/`.

**Remote = keyboard.** A Flirc USB receiver or the Pi's IR receiver with `ir-keytable` both produce
ordinary key presses, so there is no remote-specific code. If the TV's own remote works over CEC,
a small helper will turn CEC key presses into the same keys (planned). If the menu window ever
keeps focus while mpv plays, the menu forwards the buttons to mpv over IPC, so the remote still works.

## Content drive layout

```
Movies/
  1987 - Christmas at Grandma's.mp4      -> "Christmas at Grandma's", sorted by year
  Tape_03_FinalExport1080p.mp4           -> title/year from library.json (no renaming needed)
  library.json                           {"files": {"Tape_03_FinalExport1080p.mp4": {"title": "Easter at the Farm", "year": 1995}}}
  .thumbs/<movie name>.jpg               made on the PC: python tools/make_thumbnails.py E:\Movies
Photos/  (any subfolders; jpg/png/webp; EXIF rotation respected)
```

## Resume rules
Saved every ~10 s while playing and when stopped. Stopped in the first minute: the old point is
kept (so a mistaken "Start over" doesn't lose their place). Stopped in the last 90 s or played to
the end: cleared. Resumes 5 s early so the scene is recognisable.

## Not done yet (roadmap)
CEC key input, idle behaviour (screensaver/slideshow), provisioning script + read-only root,
Plymouth splash, Tailscale/firewall, admin page. See the architecture doc's dev plan.

## License
MIT, see `LICENSE`.
