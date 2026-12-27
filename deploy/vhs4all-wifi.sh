#!/usr/bin/env bash
# How this box logs in to Wi-Fi. Works without internet. Installed as /usr/local/sbin/vhs4all-wifi.
#
#   sudo vhs4all-wifi status   # what is set, what the chip offers, networks in range, chip errors
#   sudo vhs4all-wifi wpa3     # let the built-in chip use WPA3 (needed for WPA3-only networks)
#   sudo vhs4all-wifi wpa2     # keep the built-in chip on WPA2 (the default; undoes wpa3 and usb)
#   sudo vhs4all-wifi usb      # built-in chip off, use a USB Wi-Fi adapter instead
#
# After wpa3, wpa2 or usb: shut down, unplug the power for 10 seconds, plug it back in. A
# restart is not enough, because it doesn't cut the power to the Wi-Fi chip.
#
# Why this exists: the Pi 5's chip (CYW43455) can crash while logging in with WPA3 (SAE):
# "brcmf_cyw_mgmt_tx: TX Auth frame operation is timedout", then "Firmware has halted or
# crashed". See raspberrypi/linux issues 7528, 7634 and 7730.
set -euo pipefail

CONF="${VHS4ALL_WIFI_CONF:-/etc/modprobe.d/vhs4all-brcmfmac.conf}"
SYS_NET="${VHS4ALL_SYS_NET:-/sys/class/net}"
KERNEL="${VHS4ALL_KERNEL:-$(uname -r)}"

usage() { sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; }

# The driver has two WPA3 switches: SAE (bit 19) and SAE_EXT, whose bit number depends on the
# kernel. Both must be off for WPA2. The other bits here (13 = FWSUP, 21 = DUMP_OBSS) are the
# ones Raspberry Pi OS turns off itself. Leaving SAE_EXT on, as in 0x282000, is what lets a
# Pi 5 log in with WPA3.
WPA3_MASK=0x282000
wpa2_mask() {
  case "$KERNEL" in
    6.12.*) echo 0x682000 ;;          # SAE_EXT = bit 22
    6.18.*) echo 0x2282000 ;;         # SAE_EXT = bit 25
    *) echo "!! Kernel $KERNEL is not one this script knows: WPA3 may stay on. Check SAE_EXT in" \
            "the driver's feature.h" >&2
       echo 0x282000 ;;
  esac
}

current() {
  local m
  m="$(sed -n 's/^# mode: //p' "$CONF" 2>/dev/null || true)"
  if [ -n "$m" ]; then echo "$m"; else echo wpa2; fi      # older installs only knew WPA2
}

other_adapter() {      # name of a Wi-Fi adapter that isn't the built-in chip
  local d drv
  for d in "$SYS_NET"/*; do
    [ -d "$d/wireless" ] || [ -d "$d/phy80211" ] || continue
    drv="$(basename "$(readlink -f "$d/device/driver" 2>/dev/null || echo unknown)")"
    case "$drv" in brcmfmac*) ;; *) basename "$d"; return 0 ;; esac
  done
  return 1
}

write_mode() {
  local mode="$1" line text tmp
  case "$mode" in
    wpa2) line="options brcmfmac feature_disable=$(wpa2_mask)" ;;
    wpa3) line="options brcmfmac feature_disable=$WPA3_MASK" ;;
    usb)  line="blacklist brcmfmac" ;;
  esac
  text="# Written by vhs4all-wifi for kernel $KERNEL. Change it with: sudo vhs4all-wifi wpa2|wpa3|usb
# mode: $mode
$line"
  if [ "$(cat "$CONF" 2>/dev/null || true)" = "$text" ]; then
    echo "already set: $mode"
    return 0
  fi
  mkdir -p "$(dirname "$CONF")"
  tmp="$(mktemp "$CONF.XXXXXX")"
  printf '%s\n' "$text" > "$tmp"
  chmod 644 "$tmp"
  mv "$tmp" "$CONF"
  sync
  echo "set: $mode. To apply it: sudo poweroff, unplug the power for 10 seconds, plug it back in."
}

show() { printf '\n%s\n' "$*"; }

status() {
  echo "Mode: $(current)   ($CONF)"
  sed -n '/^#/!p' "$CONF" 2>/dev/null || echo "(no file: Raspberry Pi OS default)"
  if [ -e "$CONF" ] && [ -n "$(find "$CONF" -newermt "$(uptime -s)" 2>/dev/null)" ]; then
    echo "Changed since the last start: not active until the power has been pulled."
  fi
  show "Versions"
  echo "kernel $KERNEL"
  dpkg-query -W wpasupplicant network-manager firmware-brcm80211 2>/dev/null || true
  show "Adapters"
  nmcli -f DEVICE,TYPE,STATE,CONNECTION device 2>/dev/null | grep -E 'DEVICE|wifi ' || echo "none"
  show "WPA3 (SAE) offered by the adapter"
  if command -v iw >/dev/null; then
    iw phy 2>/dev/null | grep -i 'sae' | sort -u || echo "no: it can only do WPA2"
  else
    echo "unknown (iw is not installed)"
  fi
  show "Networks in range (WPA3 alone = WPA3 only; WPA2 WPA3 = takes both)"
  nmcli -f IN-USE,SSID,CHAN,SIGNAL,SECURITY device wifi list --rescan yes 2>/dev/null || echo "can't look"
  show "Saved network"
  local u
  while IFS=: read -r u _; do
    nmcli -f connection.id,802-11-wireless-security.key-mgmt,802-11-wireless-security.pmf \
      connection show uuid "$u" || true
  done < <(nmcli -t -f UUID,TYPE connection show 2>/dev/null | grep ':802-11-wireless$' || true)
  show "Wi-Fi chip messages since power-on (last 15)"
  { journalctl -k -b --no-pager 2>/dev/null || true; } | grep -iE 'brcmf|mt79' | tail -n 15 || echo "none"
}

case "${1:-}" in
  -h|--help|"") usage; exit 0 ;;
  status|wpa2|wpa3|usb|keep) ;;
  *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
esac
[ "$(id -u)" -eq 0 ] || [ -n "${VHS4ALL_WIFI_CONF:-}" ] || { echo "Run with sudo: sudo vhs4all-wifi $1" >&2; exit 1; }

case "$1" in
  status) status ;;
  keep) write_mode "$(current)" ;;       # used by provision.sh: same choice, right bits for this kernel
  usb)
    if ! dev="$(other_adapter)"; then
      echo "No working USB Wi-Fi adapter found, so nothing was changed. Plug it in and wait 10 seconds." >&2
      echo "If it is plugged in, its driver or firmware is missing: see dmesg." >&2
      exit 1
    fi
    echo "USB adapter: $dev"
    write_mode usb ;;
  *) write_mode "$1" ;;
esac
