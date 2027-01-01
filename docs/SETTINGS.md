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
"WPA3 only" next to a name means the network refuses the older WPA2 login; the box must be set
to WPA3 first (see [WPA3 networks](#wpa3-networks)). Each join, and why it failed, is kept in the
event log.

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

**Remote**: teach the box a different remote, or go back to the standard buttons.
See [Remotes](#remotes-tv-remote-ir-receivers-and-teaching-buttons) below.

**Slideshow**: how long each photo shows, 5 to 60 seconds in steps of 5. Saved in
`state/settings.json`; overrides `[slideshow] seconds`.

**Restart**: *Restart Home Movies* (the app quits and the kiosk service starts it again in a
few seconds) or *Restart the whole device* (`systemctl reboot`; logind allows it for the user on the
TV, so no extra permission). Both ask "OK to restart, BACK to cancel" first. In the dev VM the
device restart is only pretended. *Turn off the device* (`systemctl poweroff`) is for before unplugging it; it starts again
when plugged back in (or with the Pi 5's power button).

## Remotes: TV remote, IR receivers, and teaching buttons

Every remote the box hears is a kernel "rc" device, and the kernel turns its buttons into key
presses with a keymap that `deploy/provision.sh` installs:

| Remote | How it arrives | Keymap | Out of the box |
|---|---|---|---|
| The TV's own remote | HDMI-CEC, through the HDMI cable | `deploy/rc_keymaps/vhs4all-cec.toml` | arrows, OK, Back, play/pause, stop |
| An IR remote | an IR receiver: a USB Windows Media Center ("eHome", `mceusb` driver) box, a GPIO IR sensor, ... | `deploy/rc_keymaps/vhs4all-ir.toml` | the Windows MCE remote: arrows, OK, Enter, Back, play/pause, stop, >> and << |
| A keyboard (or a remote that pretends to be one) | USB/Bluetooth | none | arrows, Enter, Esc; always works, never changed |

The key presses then reach whatever is on the screen (menu or movie), so OK means Enter and
Back means Esc everywhere. For IR receivers every IR protocol is decoded (NEC, RC-5, RC-6,
Sony, ...; `deploy/ir/`), so any IR remote's buttons can be seen; buttons not in a keymap do
nothing until they are taught.

**Teach the buttons of a remote** (Settings > Remote): the box asks for **UP, DOWN,
LEFT, RIGHT, OK, BACK** one at a time. A button already used for something earlier in the
list is refused. Then comes a **test**: the new buttons are switched on, and the box asks for
UP/DOWN/LEFT/RIGHT/OK in a random order, using only the new buttons (any other button just
gets "that button isn't one of the new ones"). Passing it keeps the new buttons. If no
correct button comes for 20 seconds, the old buttons come back by themselves and nothing
is changed (like a TV's or Windows' "keep this screen setting?"). Teaching stops by itself,
changing nothing, if the first button doesn't come within 90 seconds or a later one within 30.

- Taught buttons change only those six buttons, on top of the keymap: the TV remote's other
  buttons, any other remote and the keyboard keep working as before.
- **Use the standard buttons** puts the keymap files back exactly.
- With the standard buttons (the default) the app never touches the kernel's keymaps, so a
  box nobody teaches behaves exactly as before this feature existed.
- Saved as `remote_buttons` in `state/settings.json`: one small write when a new set is kept,
  nothing else. The kernel keymaps are in RAM, so the app puts taught buttons back at every
  start and on any receiver plugged in later (checked every 5 seconds).
- In the dev VM a pretend receiver stands in: while teaching or testing, any keyboard key is a
  "remote button".

**Only while on screen.** IR remotes are ignored while the TV shows another input, so a remote
used for cable or a streaming box can't move the hidden menu or start a movie nobody sees.
`vhs4all-cec-watch.service` (`vhs4all/cecwatch.py`) listens to HDMI-CEC, never sends, and keeps
the TV's latest "now showing" announcement (ROUTING_CHANGE, ACTIVE_SOURCE, SET_STREAM_PATH)
in `/run/vhs4all-tv/state.json`. Until the TV has said something, or if that service isn't
running, IR always works: it fails open. A button arriving from the TV over HDMI also proves
the box is on screen. Turn it off with `[remote] ir_only_on_screen = false`.

**"Go to Home Movies" button.** One button that switches the TV to this box from any input
(and the only IR button that does anything while another input is showing). Teach it in
Settings > Remote: pick one nothing else uses (a colour button, Info, an unused
number). The green button of a Windows MCE remote does it out of the box
(`[remote] wake_buttons`).

**A remote the TV passes on** (a TV remote, or a universal remote set to the TV) already
drives the box through the HDMI cable. Teaching it would make every press count twice
(once as IR, once from the TV), so the teach screen notices and refuses it.

Over SSH (from the installed copy, so it matches what runs on the TV):

```bash
cd /opt/vhs4all
python3 -m vhs4all.remote                  # receivers found, keymaps, taught buttons
sudo python3 -m vhs4all.remote listen      # each button press as it arrives (Ctrl+C to stop)
sudo -u vhs python3 -m vhs4all.remote reset && sudo systemctl restart vhs4all-kiosk
                                           # forget taught buttons: standard buttons again
sudo ir-keytable                           # the kernel's own view of each receiver
```
If the app ends for any reason, its service starts it again within about 15 seconds (never the Pi), and
switches the remote's buttons back on first (`python3 -m vhs4all.remote restore`).


**Trying a USB IR receiver** (after `git pull && sudo deploy/provision.sh`): plug it in,
then `cd /opt/vhs4all && python3 -m vhs4all.remote` should list an *IR receiver*; `dmesg | tail` should mention
`mceusb` (or another IR driver). `sudo python3 -m vhs4all.remote listen` shows a line for each
press (the receiver's red light should blink too). A Windows MCE remote then works straight
away; any other remote: teach it in Settings > Remote.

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

## "The remote button did nothing": the event log

The journal is in RAM, so it is gone once someone pulls the plug. The app therefore keeps a small
diary on the card (`events.log`, at most two files of 200 KB, normally a handful of writes a day):
starts, every press of the "Go to Home Movies" button with what the TV answered, TV input changes,
receivers coming and going, and freezes. It does not record what is watched.

    cd /opt/vhs4all && sudo python3 -m vhs4all.eventlog

Without internet the date can be wrong after a power cut, so each line also has the time since
power-on. The last press is on the Status page too (Health > Home Movies button), to read out or
photograph.

What to look for after a press:

| The line says | Meaning |
|---|---|
| no line at all | the press never reached the app: remote, receiver, or the button isn't taught |
| `announced ...; TV power: on`, but the TV stayed put | the TV heard it and ignored it: TV setting or model |
| `TV did not answer` | HDMI-CEC is off on the TV (Samsung: Anynet+), or the cable |
| `GAVE UP: no HDMI address ..., TV did not answer` | the TV is off or unplugged, or the cable is out; nothing else happens |
| `GAVE UP: no HDMI address ..., TV answered` | the box missed the TV's address. It restarts once, and not again until a request has gone out |

## WPA3 networks

The Pi 5's built-in Wi-Fi chip can crash while logging in with WPA3, so the box is set to WPA2.
A network that takes both (WPA2/WPA3 "transition mode") is fine with that. A WPA3-only network is
not: the join fails. Over SSH (network cable or phone hotspot), no internet needed:

    sudo vhs4all-wifi status    # what is set, what the adapter offers, networks in range, chip errors
    sudo vhs4all-wifi wpa3      # allow WPA3 on the built-in chip
    sudo poweroff               # then unplug the power for 10 s: a restart doesn't reset the chip

Then join the network in Settings > Wi-Fi, even if it was joined before: a WPA3-only network has
to be saved as WPA3, or the box won't rejoin it after a power cut. Pull the power once more and
check that it comes back by itself.

`sudo vhs4all-wifi wpa2`, then the same power pull, undoes it. The choice survives
`deploy/provision.sh`, which can also set it while updating: `sudo deploy/provision.sh --wifi=wpa3`.

**If the chip crashes** (`status` shows "Firmware has halted" or "TX Auth frame operation is
timedout", or the adapter disappears), don't fight it. Either:

- **A travel router** that joins the Wi-Fi as a client ("repeater" mode), with a network cable to
  the box. Nothing to change on the box, and it can also click through a sign-in page.
- **A USB Wi-Fi adapter** with a driver in the Linux kernel (for WPA3: MediaTek MT7921AU). Plug it
  in, run `sudo vhs4all-wifi usb`, pull the power, join again. That turns the built-in chip off.
  It needs its firmware on the box (`sudo apt install firmware-mediatek`, with internet), so
  prepare and test it beforehand.

Reports of the same chip going deaf after half a day to two days on WPA3 exist too
([7528](https://github.com/raspberrypi/linux/issues/7528),
[7730](https://github.com/raspberrypi/linux/issues/7730)), so watch it for a few days.

## Updating a box that has no internet

Nothing is downloaded if the packages are already there. Bring a laptop with an up-to-date clone.
Either join the box to a phone hotspot (Settings > Wi-Fi) and update as usual, or connect the
laptop and the box with a network cable, share the laptop's connection (Windows: "Internet
Connection Sharing" on the Ethernet port) and use SSH. From the laptop's clone:

    git push ssh://USER@BOX/home/USER/vhs4all HEAD:refs/heads/update

then on the box:

    cd ~/vhs4all && git checkout update && sudo deploy/provision.sh && sudo reboot
