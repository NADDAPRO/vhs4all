# Settings screen and remote maintenance

The people watching never need Settings, so it is hidden. Family or staff open it when the
Wi-Fi password changes, the movie drive moves, or someone on the phone asks "what does the
status page say?". Everything deeper (updates, logs, restarts) is done over SSH, so a
mis-click on the TV can never break the box.

## Opening it

On the **Home** screen (or on the "Please plug in the movie drive" screen) press, within 10 seconds:

**▲ ▲ ▼ ▼ ◀ ▶ ◀ ▶**

Change the sequence in `config.toml` (`[settings] unlock_code`, 4+ of up/down/left/right/ok).
Settings closes itself after 5 minutes without a button press, so nobody gets stranded in it.

| Where | ▲ ▼ | ◀ | OK / ▶ | BACK |
|---|---|---|---|---|
| Left menu | choose a page | – | open the page | leave Settings |
| A page | move | back to the menu | pick (Status: check again) | back to the menu |
| Keyboard | move | move | type the key | delete a letter (leaves when empty) |

A USB keyboard plugged into the Pi also types straight into the on-screen keyboard.

## The pages

![Status](screens/settings-status.png)

**Status** (read-only): program version, system, device, uptime, clock (and whether it is set
from the internet), Wi-Fi name and signal, local address, internet yes/no, internet address,
Tailscale (remote help), movie folder with counts and free space, whether the screen is
answering, Pi power/heat warnings, temperature, memory and disk. The coloured bar on top sums
it up ("Everything looks OK" / "Needs attention: Internet").

![Wi-Fi](screens/settings-wifi.png) ![Keyboard](screens/settings-keyboard.png)

**Wi-Fi**: nearby networks, strongest first, with a padlock for password-protected ones.
OK on a network asks for its password; OK on the network already in use lets you type a new
password (the usual case when a building changes it). "Other network…" is for a hidden network.
Passwords are handed to NetworkManager and not kept by VHS4all.

![Movie drive](screens/settings-drive.png)

**Movie drive**: *Automatic* (default) uses `[media] root` from `config.toml` when it has a
Movies or Photos folder, otherwise the first drive under `/media`, `/run/media` or `/mnt` that
does, and keeps looking while none is plugged in. Picking a folder (or typing one) pins it;
the choice is saved in the state folder (`settings.json`) and survives restarts.

**Back to TV**: which HDMI input the "Back to TV" tile switches the TV to. Lists HDMI 1-4
(more if something answers higher up) and marks this box. *Show what's on each input* (on demand
only: it keeps the HDMI-CEC line busy for ~20 s, so the TV remote is slow meanwhile) adds the name
each device gives as a hint. Choosing one just saves it; try it from the Home screen's tile. There
is no "Watching TV" screen: whoever comes back to this input finds Home on its first tile.
The choice is the **port**, not the device: it never goes "back to the last
input" (residents may have wandered through other inputs first), and a replacement cable box
plugged into the same jack keeps working. Saved in `state/settings.json`; overrides
`[tv] cable_physical_address`. A TV may ignore the switch to a box that doesn't speak CEC:
test on site.

**Slideshow**: how long each photo shows, 5 to 60 seconds in steps of 5. Saved in
`state/settings.json`; overrides `[slideshow] seconds`.

**Restart**: *Restart Home Movies* (the app quits and the kiosk service starts it again in a
few seconds) or *Restart the whole device* (`systemctl reboot`; logind allows it for the user on the
TV, so no extra permission). Both ask "OK to restart, BACK to cancel" first. In the dev VM the
device restart is only pretended.

## In the dev VM

Wi-Fi is pretend ("test mode") unless the VM has a real Wi-Fi adapter, so Settings can never
change the PC's network. Any password of 8+ letters "works". Force it either way with
`[settings] wifi = "mock"` or `"nmcli"`.

## On the Pi (provisioning notes, untested)

- Wi-Fi goes through NetworkManager (`nmcli`), the default on Raspberry Pi OS (trixie).
  The kiosk user needs permission: install `deploy/50-vhs4all-networkmanager.rules` to
  `/etc/polkit-1/rules.d/`.
- `[state] dir` must be on the writable partition (resume points and `settings.json`).

## Remote maintenance over SSH (not on the TV)

```bash
python3 -m vhs4all.diagnostics        # the Status page as text (or --json)
journalctl -u vhs4all-kiosk -f        # app log
```

"Screen last answered" comes from a heartbeat the app writes every 30 s from its UI thread
(`/tmp/vhs4all-heartbeat.json`, in RAM). If it is older than 2 minutes, or says the program is
not running, the screen is frozen or gone.

**Updates must never restart the kiosk on their own.** A restart in the middle of a movie
looks like a crash to the people watching.

- No unattended upgrades that restart services or reboot. Run `sudo apt update && sudo apt upgrade`
  yourself.
- Install `deploy/needrestart-vhs4all.conf` to `/etc/needrestart/conf.d/` so `apt` only
  *lists* services to restart and never restarts `vhs4all-kiosk` itself.
- Check nothing is playing before you restart it: the heartbeat file has `"playing": true/false`.
  Then `sudo systemctl restart vhs4all-kiosk`.
- To see the screen from afar (cage is a wlroots compositor, so `grim` works):
  `sudo -u vhs XDG_RUNTIME_DIR=/run/user/$(id -u vhs) WAYLAND_DISPLAY=wayland-0 grim /tmp/screen.png`
  then copy it with `scp`.
