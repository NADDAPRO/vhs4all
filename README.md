# VHS4all app

A Raspberry Pi appliance that plays digitized home movies (VHS transfers) and a photo slideshow
on a TV, for people with little or no tech background. Everything works with **arrows, OK and
Back** on a simple remote. It boots straight into a few giant tiles, survives power cuts, and
"Back" always gets you home.

![Home screen](docs/screens/home.png)

Status: early (v0.2.0). The menu, playback with resume, events (chapters) inside tapes, the photo
slideshow and a **hidden Settings screen** (below) work on Debian 13 (x86 VM) and boot as a kiosk on
a Raspberry Pi 5 (Pi OS Lite 64-bit, trixie).

## Build a Pi player

Flash **Raspberry Pi OS Lite (64-bit)** with Raspberry Pi Imager (set a user, Wi-Fi and SSH there),
plug the Pi into the TV, then over SSH:

```bash
sudo apt-get install -y git
git clone https://github.com/NADDAPRO/vhs4all.git && cd vhs4all
sudo deploy/provision.sh --sample-media     # first time: reboot afterwards (HDMI setting)
sudo reboot
```

`deploy/provision.sh` holds every change made to the OS, and is safe to re-run: after a `git pull`
it just updates `/opt/vhs4all` and restarts the kiosk. It installs the packages, creates a locked
`vhs` user that runs the app, writes `/etc/vhs4all/config.toml` (only if missing), keeps HDMI
forced on at 1080p60 so a TV re-handshake can't take the screen away, and enables
`vhs4all-kiosk.service` (cage on tty1). Movies go in `/media/vhs4all` (`--sample-media` puts fake
ones there). Logs: `journalctl -u vhs4all-kiosk -f`.

## Hidden Settings screen (for family/staff)

> **It's there, it's just hidden.** On the **Home** screen (or the "Please plug in the movie drive"
> screen) press **▲ ▲ ▼ ▼ ◀ ▶ ◀ ▶** within 10 seconds.

- **Status** (read-only): version, OS, uptime, clock sync, Wi-Fi + signal, local and internet IP,
  internet yes/no, Tailscale, movie folder (counts, free space), screen heartbeat, Pi power/heat,
  memory, disk. A coloured bar on top sums it up.
- **Wi-Fi**: pick a network, type the password on an on-screen keyboard (also for a changed
  password or a hidden network). NetworkManager on the Pi; pretend networks in the VM.
- **Movie drive**: *Automatic* (configured folder, else the first USB drive with Movies/Photos)
  or a folder you pick or type; remembered in `state/settings.json`.
- Remote only (arrows, OK, Back). Back steps out; Settings closes itself after 5 minutes idle.
- Change the sequence with `[settings] unlock_code` in `config.toml` (4+ of up/down/left/right/ok).
- **Remote**: teach the box another remote (asks for Up, Down, Left, Right, OK, Back, then
  a short test with the new buttons; not passed in 20 s = old buttons back), or go back to the
  standard buttons. IR receivers (e.g. a USB Windows MCE receiver) work too; the MCE remote
  works out of the box. See [docs/SETTINGS.md](docs/SETTINGS.md#remotes-tv-remote-ir-receivers-and-teaching-buttons).
- **Slideshow**: seconds per photo, 5 to 60 in steps of 5.
- **Back to TV**: pick the HDMI input "Back to TV" switches to (scan for device names on demand).
- **Restart**: restart Home Movies, or the whole device (asks to confirm first).
- **Not on the TV, SSH only:** package updates, logs, restarts. `python3 -m vhs4all.diagnostics`
  prints the Status page over SSH, including whether the screen is still answering and whether
  a movie is playing. Updates must never restart the kiosk on their own.

Details, screenshots and the Pi notes: [docs/SETTINGS.md](docs/SETTINGS.md).

| | |
|---|---|
| ![Settings: Status](docs/screens/settings-status.png) | ![Settings: Wi-Fi](docs/screens/settings-wifi.png) |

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
| Home Movies list | move | – | open the tape (plays at once if it has no events and no resume point) | home |
| Tape | move | – | play from *Keep watching*, *Start from the beginning*, or any event | back to the list |
| Playing (mpv) | previous / next event | 10 s back / 30 s forward | pause / play (shows the event name) | stop, save place, back to list |
| Photos | – | previous / next | pause | home |
| "Watching TV" | any button: switch the TV back to the Pi, go home | | | |
| Settings (hidden) | ▲ ▲ ▼ ▼ ◀ ▶ ◀ ▶ on Home opens it: Status, Wi-Fi, Movie drive. See [docs/SETTINGS.md](docs/SETTINGS.md) | | | |

## How it fits together

```
vhs4all/
  app.py        Qt/QML front end + Backend object (the only Qt-aware Python)
  qml/          Main (key routing) · Home · MovieList · TapeScreen · Slideshow · MessageScreen · Theme
                Settings · SettingsList · OnScreenKeyboard (hidden settings for family/staff)
  library.py    finds movies/photos, titles from "YYYY - Title" names or Movies/library.json
  chapters.py   events inside a tape (same-name .txt, OGM format), dates, time parsing
  resume.py     resume points, atomic JSON writes (power-cut safe)
  player.py     runs mpv as a child process, polls position over mpv's IPC socket
  tv.py         TvControl: MockTv (VM) / CecTv (Pi, cec-ctl; untested on the Samsung)
  wifi.py       Wi-Fi list/join: NmcliWifi (NetworkManager) / MockWifi (VM)
  media.py      finds the movie drive (automatic or picked in Settings), settings.json
  eventlog.py     small diary that survives a power cut; `python3 -m vhs4all.eventlog` over SSH
  diagnostics.py  Status page facts + heartbeat; also `python3 -m vhs4all.diagnostics` over SSH
config/
  config.example.toml
  mpv/          mpv.conf, input.conf (remote keys during playback), scripts/vhs4all.lua ("Paused", event names, Up/Down)
scripts/        dev-setup-debian.sh, run-kiosk.sh
deploy/         provision.sh (builds a Pi), vhs4all-kiosk.service (cage on tty1), kiosk-session.sh (sets 1080p60, starts app),
                vhs4all-wifi.sh (WPA2 / WPA3 / USB adapter switch),
                polkit rule for Wi-Fi changes, needrestart rule (updates never restart the kiosk)
tools/          make_sample_media.sh, make_thumbnails.py, import_chapters.py (run on the PC)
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

The movies folder can be called `Movies` or `Home Movies` (any case). If a drive has both,
their movies are shown together in one list.

```
Movies/
  1987 - Christmas at Grandma's.mp4      -> "Christmas at Grandma's", sorted by year
  Tape_03_FinalExport1080p.mp4           -> title/year from library.json (no renaming needed)
  library.json                           {"files": {"Tape_03_FinalExport1080p.mp4": {"title": "Easter at the Farm", "year": 1995}}}
  .thumbs/<movie name>.jpg               made on the PC: python tools/make_thumbnails.py E:\Movies
Photos/  (any subfolders; jpg/png/webp; EXIF rotation respected)
```

## Events (chapters) inside a tape

Long compilation tapes can list their events. **Put a .txt with the same name as the movie next to
it** (flat folder, nothing else to set up). `Tape03.txt`, `Tape03Chapters.txt`, `Tape03 Chapters.txt`,
`Tape03_chapters.txt` and `Tape03.chapters.txt` all work, any capitalization:

```
Movies/
  Tape_03_FinalExport1080p.mp4
  Tape_03_FinalExport1080p.txt
```

The .txt is the common OGM chapter format (MKVToolNix and many editors read/write it):

```
CHAPTER01=00:00:00.000
CHAPTER01NAME=June 2, 1990 Backyard picnic
CHAPTER02=00:01:09.000
CHAPTER02NAME=December 18, 1991 School holiday program
```

A date at the start of a name ("June 2, 1990", "6/2/1990", "1990-06-02") is shown beside the event,
and the tape list shows the year range ("1990–1992 · 36 events"). Times are elapsed time in the
exported movie.

Have the log in a spreadsheet instead? Convert it on the PC (also accepts .csv or an OGM .txt):

```
pip install openpyxl
python tools/import_chapters.py "Tape 03 log.xlsx" "E:\Movies\Tape_03_FinalExport1080p.mp4" --dry-run
python tools/import_chapters.py "Tape 03 log.xlsx" "E:\Movies\Tape_03_FinalExport1080p.mp4"
```

It guesses the time and description columns; `--time-col`, `--title-col`, `--prefix-col Date`,
`--offset` and `--sheet` override it. While a tape plays, each event's name shows for a few seconds
as it starts and on the pause screen, and Up/Down jump to the previous/next event.

## Resume rules
Kept in memory and written to the SD card once a minute while playing, once on pause, and when
stopped (a power cut loses at most a minute; few writes, so the card lasts). Stopped in the first minute: the old point is
kept (so a mistaken "Start over" doesn't lose their place). Stopped in the last 90 s or played to
the end: cleared. Resumes 5 s early so the scene is recognisable.

## Not done yet (roadmap)
CEC key input, idle behaviour (screensaver/slideshow), provisioning script + read-only root,
Plymouth splash, Tailscale/firewall. Settings Wi-Fi is untested on real NetworkManager hardware yet. See the architecture doc's dev plan.

## License
MIT, see `LICENSE`.
