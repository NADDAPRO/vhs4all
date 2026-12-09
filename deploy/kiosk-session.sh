#!/bin/sh
# Runs inside cage (started by vhs4all-kiosk.service): set the TV mode, then start the app.
# cage always picks the TV's "preferred" mode, which on a 4K TV is 3840x2160 at 30 Hz.
# 1080p at 60 Hz is smoother for the menu, lighter on the Pi, and the tapes are <= 1080p.
# Best effort: if the TV doesn't offer the mode, keep whatever cage chose.
MODE="${VHS4ALL_MODE:-1920x1080@60}"
for out in $(wlr-randr 2>/dev/null | awk '/^[^ ]/ {print $1}'); do
  wlr-randr --output "$out" --mode "$MODE" 2>/dev/null \
    || wlr-randr --output "$out" --mode "${MODE%@*}" 2>/dev/null \
    || echo "kiosk-session: could not set $MODE on $out, keeping the TV's choice" >&2
done
exec /usr/bin/python3 -m vhs4all
