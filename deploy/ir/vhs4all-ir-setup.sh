#!/bin/sh
# Run by udev (deploy/ir/91-vhs4all-ir.rules) when a remote receiver appears, after the
# standard ir-keytable rule has loaded its keymap from /etc/rc_maps.cfg.
# For IR receivers (not the TV's HDMI-CEC): decode every IR protocol, not only the one
# in the keymap, so any IR remote's buttons can be seen and taught in Settings.
# Buttons that aren't in a keymap still do nothing.
rc="$1"
[ -n "$rc" ] && [ -d "/sys/class/rc/$rc" ] || exit 0
driver="$(sed -n 's/^DRV_NAME=//p' "/sys/class/rc/$rc/uevent")"
[ "$driver" = cec ] && exit 0
/usr/bin/ir-keytable -s "$rc" -p all >/dev/null 2>&1 \
  && logger -t vhs4all-ir "$rc ($driver): all IR protocols on" \
  || logger -t vhs4all-ir "$rc ($driver): could not switch on all IR protocols"
exit 0
