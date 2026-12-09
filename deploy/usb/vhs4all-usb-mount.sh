#!/bin/sh
# Called by udev (90-vhs4all-usb.rules) when a USB disk partition with a filesystem
# appears: mount it READ-ONLY at /media/vhs4all, where the app looks for Movies/Photos.
# Read-only means pulling the drive out without "ejecting" can never damage it.
# The mount unit is bound to the device, so unplugging unmounts it by itself.
# Only one drive at a time: if something is already mounted there, do nothing.
dev="/dev/$1"
target=/media/vhs4all
mountpoint -q "$target" && exit 0
exec /usr/bin/systemd-mount --no-block --collect --automount=no \
  -o ro,noatime,nodev,nosuid,noexec "$dev" "$target"
