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

# Remote screen for family helping over the phone: a VNC server showing the TV picture,
# with keyboard and mouse control (arrows, Enter and Esc work like the remote). It listens
# ONLY on this Pi's Tailscale address, so nobody on the facility's network can reach it;
# the tailnet is the lock. It waits until Tailscale is up and comes back if it stops.
# In the service: VHS4ALL_SCREEN_VIEW=0 turns it off, VHS4ALL_SCREEN_VIEW_ONLY=1 = watch only.
if [ "${VHS4ALL_SCREEN_VIEW:-1}" = 1 ] && command -v wayvnc >/dev/null && command -v tailscale >/dev/null; then
  input=""
  [ "${VHS4ALL_SCREEN_VIEW_ONLY:-0}" = 1 ] && input="--disable-input"
  (
    while :; do
      ip="$(tailscale ip -4 2>/dev/null | head -n 1)"
      [ -n "$ip" ] && wayvnc $input --max-fps=10 --name="Home Movies" "$ip"   # port 5900
      sleep 15
    done
  ) &
fi

exec /usr/bin/python3 -m vhs4all
