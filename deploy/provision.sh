#!/usr/bin/env bash
# Turn a fresh Raspberry Pi OS Lite (64-bit, trixie) install into a VHS4all player.
#
#   git clone https://github.com/NADDAPRO/vhs4all.git && cd vhs4all
#   sudo deploy/provision.sh                 # build / update the player
#   sudo deploy/provision.sh --sample-media  # also make a fake movie drive to test with
#
# Safe to re-run: every step checks before it changes anything, so running it again
# after a `git pull` just updates the app and restarts the kiosk.
# Every change made to the OS for the player lives in this file, so a new Pi
# built from a fresh SD card ends up identical.
set -euo pipefail

KIOSK_USER=vhs                       # runs the app; no password, no shell
APP_DIR=/opt/vhs4all                 # installed copy of the app
CONF_DIR=/etc/vhs4all
STATE_DIR=/var/lib/vhs4all           # resume points (the only thing the app writes)
MEDIA_DIR=/media/vhs4all             # the movie drive is mounted here
SERVICE=vhs4all-kiosk.service

SAMPLE_MEDIA=0
for arg in "$@"; do
  case "$arg" in
    --sample-media) SAMPLE_MEDIA=1 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo $0 $*" >&2; exit 1; }
REPO="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$REPO/vhs4all/app.py" ] || { echo "Run from a VHS4all checkout" >&2; exit 1; }

step() { printf '\n>> %s\n' "$*"; }

# --- 1. Packages ----------------------------------------------------------------
step "Packages"
PKGS=(
  mpv cage wlr-randr v4l-utils ir-keytable ffmpeg rsync git
  python3
  python3-pyside6.qtcore python3-pyside6.qtgui python3-pyside6.qtqml python3-pyside6.qtquick
  qml6-module-qtquick qml6-module-qtquick-window qml6-module-qtqml-workerscript
  qt6-wayland
  pipewire wireplumber
  fonts-dejavu-core fonts-noto-color-emoji   # the menu's icons are emoji
  wayvnc                                     # remote screen over Tailscale (kiosk-session.sh)
  exfatprogs ntfs-3g                         # movie drives formatted exFAT or NTFS
  fail2ban python3-systemd                   # blocks SSH password guessing (reads the journal)
)
missing=()
for p in "${PKGS[@]}"; do
  dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "install ok installed" || missing+=("$p")
done
if [ ${#missing[@]} -gt 0 ]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y --no-install-recommends "${missing[@]}"
else
  echo "all installed"
fi

# --- 2. Kiosk user ----------------------------------------------------------------
step "Kiosk user '$KIOSK_USER'"
if ! id "$KIOSK_USER" >/dev/null 2>&1; then
  useradd --system --create-home --home-dir "/home/$KIOSK_USER" \
          --shell /usr/sbin/nologin --comment "VHS4all kiosk" "$KIOSK_USER"
fi
passwd -l "$KIOSK_USER" >/dev/null           # nobody can log in as it
# video/render: GPU and HDMI-CEC, input: remote/keyboard, audio: HDMI sound
usermod -aG video,render,input,audio "$KIOSK_USER"
id "$KIOSK_USER"

# --- 3. App files -----------------------------------------------------------------
step "App -> $APP_DIR"
# Refuse to install app code that doesn't even compile: the kiosk keeps the old version.
if ! python3 -c 'import pathlib, sys
bad = 0
for f in sorted(pathlib.Path(sys.argv[1]).rglob("*.py")):
    try:
        compile(f.read_text(encoding="utf-8"), str(f), "exec")
    except SyntaxError as e:
        print(f"{f}:{e.lineno}: {e.msg}", file=sys.stderr)
        bad += 1
sys.exit(1 if bad else 0)' "$REPO/vhs4all"; then
  echo "!! the app code has errors; nothing was installed, the kiosk keeps the old version" >&2
  exit 1
fi
install -d -m 755 "$APP_DIR"
rsync -a --delete --exclude '__pycache__' "$REPO/vhs4all/" "$APP_DIR/vhs4all/"
rsync -a --delete "$REPO/config/" "$APP_DIR/config/"
install -m 755 "$REPO/deploy/kiosk-session.sh" "$APP_DIR/kiosk-session.sh"
chown -R root:root "$APP_DIR"
chmod -R u=rwX,go=rX "$APP_DIR"
git -c safe.directory="$REPO" -C "$REPO" rev-parse --short HEAD > "$APP_DIR/VERSION" 2>/dev/null || echo unknown > "$APP_DIR/VERSION"
echo "version $(cat "$APP_DIR/VERSION")"

# --- 4. Config and folders --------------------------------------------------------
step "Config and folders"
install -d -m 755 "$CONF_DIR" "$MEDIA_DIR"
install -d -m 750 -o "$KIOSK_USER" -g "$KIOSK_USER" "$STATE_DIR"
if [ ! -f "$CONF_DIR/config.toml" ]; then
  # Start from the example and switch the dev values to the Pi ones.
  sed -e "s|^root = .*|root = \"$MEDIA_DIR\"|" \
      -e "s|^dir = .*|dir = \"$STATE_DIR/state\"|" \
      -e 's|^backend = .*|backend = "cec"|' \
      "$REPO/config/config.example.toml" > "$CONF_DIR/config.toml"
  echo "wrote $CONF_DIR/config.toml"
else
  echo "keeping existing $CONF_DIR/config.toml"
fi
chmod 644 "$CONF_DIR/config.toml"

if [ "$SAMPLE_MEDIA" -eq 1 ]; then
  step "Sample media in $MEDIA_DIR (first run takes a few minutes)"
  "$REPO/tools/make_sample_media.sh" "$MEDIA_DIR" 60
  chmod -R a+rX "$MEDIA_DIR"
fi

# --- 5. HDMI output ---------------------------------------------------------------
# Force HDMI-1 on instead of following hotplug (the 1080p60 mode is set again by
# kiosk-session.sh, because cage ignores the kernel mode and picks the TV's favourite):
#  - When the TV switches inputs, goes to standby or re-handshakes (CEC does this at
#    start-up), HDMI briefly reads "disconnected". The compositor then has no screen
#    and the app dies. Forcing the connector on ('D') keeps the screen there.
#  - A 4K TV would otherwise get 4K at 30 Hz; the tapes are 1080p or less, and
#    1080p60 is lighter on the GPU and smoother for the menu.
# Needs a reboot to take effect (the script says so when it changes it).
step "HDMI output"
CMDLINE=/boot/firmware/cmdline.txt
HDMI_ARG="video=HDMI-A-1:1920x1080M@60D"
REBOOT_NEEDED=0
if ! grep -qw -- "$HDMI_ARG" "$CMDLINE"; then
  [ -f "$CMDLINE.orig" ] || cp "$CMDLINE" "$CMDLINE.orig"
  # cmdline.txt must stay one line: drop any older video=HDMI-A-1 setting, append ours.
  sed -i -e 's/ *video=HDMI-A-1:[^ ]*//g' -e "s|\$| $HDMI_ARG|" "$CMDLINE"
  REBOOT_NEEDED=1
  echo "set $HDMI_ARG (reboot needed)"
else
  echo "already set"
fi

# --- 6. Remotes: the TV remote over HDMI-CEC, and IR receivers ---------------------
# The kernel turns remote buttons into key presses. These keymaps make OK and Back arrive
# as Enter and Esc, like a keyboard:
#   vhs4all-cec.toml  the TV's own remote, through the HDMI cable
#   vhs4all-ir.toml   any IR receiver (USB Windows MCE receiver, GPIO sensor, ...): the MCE
#                     remote works out of the box; other remotes are taught in Settings
# The rc_maps.cfg lines (first match wins) make udev load them whenever a receiver appears,
# i.e. at every boot and when a USB receiver is plugged in. For IR receivers our udev rule
# then switches on every IR protocol, so any remote's buttons can be seen and taught.
# Buttons taught in Settings > Remote buttons are applied by the app on top of these.
step "Remotes (HDMI-CEC and IR keys)"
install -D -m 644 "$REPO/deploy/rc_keymaps/vhs4all-cec.toml" /etc/rc_keymaps/vhs4all-cec.toml
install -D -m 644 "$REPO/deploy/rc_keymaps/vhs4all-ir.toml"  /etc/rc_keymaps/vhs4all-ir.toml
# Our lines go first, in this order (CEC must match before the IR catch-all). Re-written
# every run, so an older single CEC line is replaced cleanly.
RC_CEC="cec	*	/etc/rc_keymaps/vhs4all-cec.toml"
RC_IR="*	*	/etc/rc_keymaps/vhs4all-ir.toml"
if [ "$(head -n 3 /etc/rc_maps.cfg)" != "# VHS4all: remotes (deploy/provision.sh)
$RC_CEC
$RC_IR" ]; then
  sed -i -e '/^# VHS4all: /d' -e '\|/etc/rc_keymaps/vhs4all-|d' /etc/rc_maps.cfg
  sed -i "1i # VHS4all: remotes (deploy/provision.sh)\n$RC_CEC\n$RC_IR" /etc/rc_maps.cfg
  echo "rc_maps.cfg updated"
fi
install -D -m 755 "$REPO/deploy/ir/vhs4all-ir-setup.sh" /usr/local/lib/vhs4all/vhs4all-ir-setup.sh
install -D -m 644 "$REPO/deploy/ir/91-vhs4all-ir.rules" /etc/udev/rules.d/91-vhs4all-ir.rules
udevadm control --reload
for rc in /sys/class/rc/rc*; do
  [ -e "$rc/uevent" ] || continue
  drv="$(sed -n 's/^DRV_NAME=//p' "$rc/uevent")"
  name="$(basename "$rc")"
  if [ "$drv" = cec ]; then
    ir-keytable -s "$name" -c -w /etc/rc_keymaps/vhs4all-cec.toml >/dev/null
    echo "TV remote (HDMI-CEC): keymap loaded on $name"
  else
    ir-keytable -s "$name" -c -w /etc/rc_keymaps/vhs4all-ir.toml >/dev/null
    /usr/local/lib/vhs4all/vhs4all-ir-setup.sh "$name"
    echo "IR receiver ($drv): keymap loaded on $name, all IR protocols on"
  fi
done
# Which TV input is showing (listens to HDMI-CEC, never sends): the app ignores IR
# remotes while another input is on screen, so a remote used for cable can't move the
# hidden menu. Restarted on every run so it picks up new app code.
install -m 644 "$REPO/deploy/vhs4all-cec-watch.service" /etc/systemd/system/vhs4all-cec-watch.service
systemctl daemon-reload
systemctl enable vhs4all-cec-watch.service >/dev/null 2>&1
systemctl restart vhs4all-cec-watch.service || echo "!! vhs4all-cec-watch did not start: journalctl -u vhs4all-cec-watch" >&2
# The usual USB IR receivers (Windows MCE "eHome" boxes) use the kernel's mceusb driver,
# which loads by itself when one is plugged in. Just say whether this kernel has it.
modinfo mceusb >/dev/null 2>&1 && echo "USB MCE IR receivers supported (mceusb driver present)" \
  || echo "!! this kernel has no mceusb driver: USB MCE IR receivers won't work" >&2

# --- Sound: PipeWire for the kiosk user only ----------------------------------------
# mpv plays through PipeWire, which keeps the HDMI output fed with silence between
# sounds (see deploy/wireplumber/). It runs only in the kiosk user's session: if the
# admin's SSH login also started one, it could grab the HDMI sound card first.
step "Sound (PipeWire)"
install -D -m 644 "$REPO/deploy/wireplumber/51-vhs4all-hdmi-always-on.conf"   /etc/wireplumber/wireplumber.conf.d/51-vhs4all-hdmi-always-on.conf
systemctl --global disable pipewire.socket pipewire.service filter-chain.service >/dev/null 2>&1 || true
KHOME="$(getent passwd "$KIOSK_USER" | cut -d: -f6)"
for unit in sockets.target.wants/pipewire.socket default.target.wants/pipewire.service             default.target.wants/wireplumber.service; do
  install -d -o "$KIOSK_USER" -g "$KIOSK_USER" "$KHOME/.config" "$KHOME/.config/systemd"     "$KHOME/.config/systemd/user" "$KHOME/.config/systemd/user/$(dirname "$unit")"
  ln -sfn "/usr/lib/systemd/user/$(basename "$unit")" "$KHOME/.config/systemd/user/$unit"
done
chown -h "$KIOSK_USER:$KIOSK_USER" "$KHOME"/.config/systemd/user/*/*
echo "PipeWire enabled for $KIOSK_USER only"
# Already running (re-run): apply full volume now too. The setting covers fresh installs.
KUID="$(id -u "$KIOSK_USER")"
if [ -S "/run/user/$KUID/pipewire-0" ]; then
  sudo -u "$KIOSK_USER" XDG_RUNTIME_DIR="/run/user/$KUID" wpctl set-volume @DEFAULT_AUDIO_SINK@ 1.0 || true
fi

# --- After apt upgrades: never restart the kiosk mid-movie ------------------------
if [ -f "$REPO/deploy/needrestart-vhs4all.conf" ]; then
  install -D -m 644 "$REPO/deploy/needrestart-vhs4all.conf" /etc/needrestart/conf.d/vhs4all.conf
fi

# --- Wi-Fi from the Settings screen ---------------------------------------------------
# Polkit rule: the kiosk user (only it) may change NetworkManager settings without a
# password, so staff can join a new Wi-Fi network from the TV. The app keeps only one
# saved network (vhs4all/wifi.py). Without this rule the Wi-Fi page can only look.
if [ -f "$REPO/deploy/50-vhs4all-networkmanager.rules" ]; then
  step "Wi-Fi permission for the Settings screen"
  install -D -m 644 "$REPO/deploy/50-vhs4all-networkmanager.rules" \
    /etc/polkit-1/rules.d/50-vhs4all-networkmanager.rules
  echo "installed polkit rule"
fi

# --- SSH: slow down password guessing ----------------------------------------------------
# SSH stays open on every network (so any family can reach their box their own way), but
# fail2ban blocks an address for an hour after 5 failed logins in 10 minutes. Tailscale
# addresses are never blocked. Logs to the journal and keeps bans in memory: no SD writes.
step "SSH guessing protection (fail2ban)"
install -D -m 644 "$REPO/deploy/fail2ban/jail-vhs4all.local" /etc/fail2ban/jail.d/vhs4all.local
install -D -m 644 "$REPO/deploy/fail2ban/fail2ban-vhs4all.local" /etc/fail2ban/fail2ban.d/vhs4all.local
systemctl enable fail2ban >/dev/null 2>&1
systemctl restart fail2ban
# Left over from the package's first start, before our settings: never written again.
rm -f /var/lib/fail2ban/fail2ban.sqlite3 /var/log/fail2ban.log
for i in 1 2 3 4 5 6 7 8 9 10; do fail2ban-client ping >/dev/null 2>&1 && break; sleep 1; done
fail2ban-client status sshd >/dev/null 2>&1 && echo "fail2ban watching SSH: 5 tries / 10 min -> 1 h block" \
  || echo "!! fail2ban did not start: journalctl -u fail2ban" >&2

# --- No passwords left lying around by Raspberry Pi Imager --------------------------------
# Imager's first-boot setup (cloud-init) leaves the Wi-Fi password and the login password's
# hash in plain text on the boot partition (/boot/firmware/network-config, user-data, which
# any account can read), and cloud-init copies them into /var/lib/cloud and its log. Once that
# first boot is done they are not needed: NetworkManager keeps its own root-only copy of the
# Wi-Fi password. So switch cloud-init off, blank the secrets, and clear its copies and logs.
step "Passwords left by Pi Imager"
if [ -f /var/lib/cloud/instance/boot-finished ] || [ -f /etc/cloud/cloud-init.disabled ]; then
  touch /etc/cloud/cloud-init.disabled 2>/dev/null || true
  scrubbed=0
  for f in /boot/firmware/network-config /boot/firmware/user-data; do
    if [ -f "$f" ] && grep -qiE '^\s*(password|passwd|hashed_passwd|plain_text_passwd|psk)\s*:' "$f"; then
      sed -i -E '/^\s*(password|passwd|hashed_passwd|plain_text_passwd|psk)\s*:/Id' "$f"
      scrubbed=1
    fi
  done
  if [ "$scrubbed" -eq 1 ] || [ -d /var/lib/cloud/instances ]; then
    command -v cloud-init >/dev/null && cloud-init clean --logs >/dev/null 2>&1 || true
    echo "cloud-init off; plain-text passwords removed from the boot partition and its copies"
  else
    echo "nothing left to clean"
  fi
else
  echo "first-boot setup hasn't finished yet; run this script again after it has"
fi

# --- Wi-Fi chip: WPA2 login, not WPA3 ----------------------------------------------------
# The Pi's Wi-Fi chip (CYW43455) firmware crashes while logging in to networks that offer
# WPA3 (SAE): "brcmf_cyw_mgmt_tx: TX Auth frame operation is timedout", then "Firmware has
# halted or crashed", over and over, so the box never stays on Wi-Fi. Turning off the
# chip's SAE and firmware-supplicant features makes it log in with WPA2, which every
# WPA2/WPA3 network accepts. Takes effect after a power cut (a reboot doesn't reset the chip).
step "Wi-Fi chip (WPA2 login)"
WIFI_CONF=/etc/modprobe.d/vhs4all-brcmfmac.conf
WIFI_LINE="options brcmfmac feature_disable=0x82000"
if [ "$(cat "$WIFI_CONF" 2>/dev/null)" != "$WIFI_LINE" ]; then
  printf '%s\n' "$WIFI_LINE" > "$WIFI_CONF"
  echo "set; unplug the power for 10 s to apply"
else
  echo "already set"
fi

# --- Go easy on the SD card --------------------------------------------------------------
# Already true on Pi OS: / is mounted noatime, /tmp is RAM, swap is zram (RAM), and the
# journal is kept in RAM (Storage=volatile). Our drop-in makes the journal setting ours and
# caps it. Background jobs that only rewrite files on the card are switched off:
#   apt-daily / apt-daily-upgrade: re-download ~150 MB of package lists; nothing installs
#     updates automatically here anyway (updates are done on purpose, with this script).
#   man-db: rebuilds the manual-page index nobody reads on a TV box.
# Swap stays zram (compressed RAM) only: Pi OS's default "zram+file" also copies idle
# swapped-out memory to /var/swap on the card (rpi-zram-writeback). Applies from next boot.
step "SD card wear"
install -d /etc/systemd/journald.conf.d
cat > /etc/systemd/journald.conf.d/60-vhs4all.conf <<'EOF'
# VHS4all: logs in RAM only (lost on reboot), at most 64 MB.
[Journal]
Storage=volatile
RuntimeMaxUse=64M
EOF
systemctl restart systemd-journald.service
if [ -d /etc/rpi ]; then
  install -d /etc/rpi/swap.conf.d
  cat > /etc/rpi/swap.conf.d/60-vhs4all.conf <<'EOF'
# VHS4all: swap in RAM only, never written to the SD card.
[Main]
Mechanism=zram
EOF
fi
for t in apt-daily.timer apt-daily-upgrade.timer man-db.timer; do
  if systemctl list-unit-files "$t" >/dev/null 2>&1 && systemctl is-enabled -q "$t" 2>/dev/null; then
    systemctl disable --now "$t" >/dev/null 2>&1 && echo "disabled $t"
  fi
done
echo "journal in RAM (64 MB max); no background rewrites of the card"

# --- Hardware watchdog ---------------------------------------------------------------------
# If the whole system locks up, the Pi's own watchdog chip restarts it after a minute, instead
# of someone having to pull the plug. (A frozen app is handled by the app itself, see app.py.)
# Read by systemd at boot, so it applies from the next restart.
step "Hardware watchdog"
install -d /etc/systemd/system.conf.d
cat > /etc/systemd/system.conf.d/60-vhs4all-watchdog.conf <<'EOF'
# VHS4all: restart the Pi if the system stops responding for a minute.
[Manager]
RuntimeWatchdogSec=1min
EOF
echo "on from the next restart"

# --- Movie drive: plug in a USB drive and it appears ------------------------------------
# udev mounts the first USB drive read-only at $MEDIA_DIR (the app's media folder); pulling
# it out unmounts it. Whatever is in $MEDIA_DIR on the SD card (e.g. --sample-media) is
# simply hidden while a drive is in.
step "Movie drive (USB, read-only)"
install -D -m 755 "$REPO/deploy/usb/vhs4all-usb-mount.sh" /usr/local/lib/vhs4all/vhs4all-usb-mount.sh
install -D -m 644 "$REPO/deploy/usb/90-vhs4all-usb.rules" /etc/udev/rules.d/90-vhs4all-usb.rules
udevadm control --reload
udevadm trigger --action=add --subsystem-match=block   # a drive already plugged in
echo "USB drives mount read-only at $MEDIA_DIR"

# --- Outside access: Tailscale ---------------------------------------------------------
# Lets the family reach the player from home (SSH, and later screen viewing) without
# opening anything on the facility's network. Installed from Tailscale's own apt repo.
# Joining a tailnet is a person's job: run `sudo tailscale up` once and open the link
# it prints (then, in the admin console, turn off key expiry for this machine).
step "Outside access (Tailscale)"
if ! command -v tailscale >/dev/null; then
  . /etc/os-release
  curl -fsSL "https://pkgs.tailscale.com/stable/debian/${VERSION_CODENAME}.noarmor.gpg" \
    -o /usr/share/keyrings/tailscale-archive-keyring.gpg
  curl -fsSL "https://pkgs.tailscale.com/stable/debian/${VERSION_CODENAME}.tailscale-keyring.list" \
    -o /etc/apt/sources.list.d/tailscale.list
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq tailscale
fi
systemctl enable --now tailscaled >/dev/null 2>&1
if tailscale status >/dev/null 2>&1; then
  echo "tailscale connected: $(tailscale ip -4 2>/dev/null | head -1)"
else
  echo "!! tailscale not logged in yet: run 'sudo tailscale up' and open the link" >&2
fi

# --- Screen viewing: only our own wayvnc -------------------------------------------------
# Pi OS's wayvnc package also ships a system-wide wayvnc.service, enabled, that listens on
# EVERY network (including the facility's). The player starts its own view-only copy on the
# Tailscale address instead (kiosk-session.sh), so the packaged one is masked.
step "Screen viewing (Tailscale only)"
for u in wayvnc.service wayvnc-control.service; do
  if [ "$(systemctl is-enabled "$u" 2>/dev/null)" != masked ]; then
    systemctl disable --now "$u" >/dev/null 2>&1 || true
  fi
done
systemctl mask wayvnc.service >/dev/null 2>&1
echo "system-wide wayvnc masked; the kiosk's own wayvnc listens on the Tailscale address only"

# --- 7. Boot straight into the kiosk ----------------------------------------------
step "Kiosk service"
install -m 644 "$REPO/deploy/$SERVICE" "/etc/systemd/system/$SERVICE"
systemctl daemon-reload
systemctl enable "$SERVICE"
systemctl set-default graphical.target
systemctl restart "$SERVICE"
# Restart=always hides a crash loop from is-active, so watch the restart counter too.
sleep 8
restarts="$(systemctl show "$SERVICE" -p NRestarts --value)"
if systemctl is-active --quiet "$SERVICE" && [ "$restarts" = 0 ]; then
  echo "kiosk running"
else
  echo "!! kiosk not running cleanly (restarts: $restarts); last log lines:" >&2
  journalctl -u "$SERVICE" -n 30 --no-pager >&2
  [ "$REBOOT_NEEDED" -eq 1 ] && echo "!! (HDMI setting changed: reboot and check again)" >&2
  exit 1
fi

step "Done. Version $(cat "$APP_DIR/VERSION"). Logs: journalctl -u $SERVICE -f"
[ "$REBOOT_NEEDED" -eq 0 ] || echo ">> Reboot to apply the HDMI setting: sudo reboot"
