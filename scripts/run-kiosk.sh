#!/usr/bin/env bash
# Run VHS4all exactly the way the Pi will: inside the cage kiosk compositor.
#  - From a GNOME session: opens cage as a window (nested). Close it with Ctrl+C here.
#  - From a text console (Ctrl+Alt+F3, log in): takes over the whole screen, like the Pi.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
export QT_QPA_PLATFORM=wayland
exec cage -- "$PY" -m vhs4all "$@"
