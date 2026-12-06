# VHS4all dev VM on a Windows PC (VirtualBox)

Goal: a Debian 13 "trixie" x86 VM that matches Raspberry Pi OS (also trixie), where the app runs
with the TV/CEC side mocked. You edit from Windows with **VS Code Remote-SSH**, which is exactly
how you'll work on the real Pi later, so nothing about the workflow changes when it arrives.

## 1. VirtualBox
- You have **7.0.8** (2023). Update to the current **7.2.x** first (virtualbox.org/wiki/Downloads),
  plus the matching Extension Pack. The 7.0 Guest Additions are old for trixie's 6.12 kernel, and
  7.2 has the newer Wayland/VMSVGA fixes. Existing VMs carry over.
- If Hyper-V / WSL2 is enabled on Windows, VirtualBox shows a green turtle and runs a bit slower.
  That's fine for this.

## 2. Create the VM
- ISO: latest `debian-13.*-amd64-netinst.iso` from debian.org.
- New VM, type Linux / Debian (64-bit). **Skip unattended install** (so you choose the desktop).
- 4 CPUs, 4–8 GB RAM, 40 GB disk (dynamic).
- Display: **VMSVGA**, 128 MB video memory, **3D acceleration on** (turn it off if video playback is black or glitchy).
- Network: NAT, then *Settings > Network > Port Forwarding*: `ssh  TCP  127.0.0.1  2222 -> 22`.
- Install Debian: in *Software selection* tick **Debian desktop + GNOME** and **SSH server**.
  Create your user (e.g. `dev`). **Leave the root password empty** so your user gets sudo.
  (If you set one by mistake: `su -`, `/usr/sbin/usermod -aG sudo <you>`, reboot, check `sudo whoami`,
  and only then `sudo passwd -l root`.)

## 3. Inside the VM
```bash
sudo apt install -y git build-essential dkms linux-headers-$(uname -r)
# Devices > Insert Guest Additions CD image, then:
sudo sh /media/cdrom0/VBoxLinuxAdditions.run && sudo reboot
```
(Guest Additions = auto-resize and clipboard. Optional, since you'll mostly work over SSH.)

## 4. Connect VS Code from Windows
`%USERPROFILE%\.ssh\config`:
```
Host vhs-vm
  HostName 127.0.0.1
  Port 2222
  User dev
```
Then `ssh-copy-id`-equivalent (paste your Windows public key into `~/.ssh/authorized_keys` in the VM)
and in VS Code: *Remote-SSH: Connect to Host... > vhs-vm*. Later the Pi is just another `Host` entry
(over Tailscale once that's set up).

## 5. Get the code and run it
```bash
git clone https://github.com/NADDAPRO/vhs4all.git ~/vhs4all
cd ~/vhs4all
scripts/dev-setup-debian.sh          # apt packages; falls back to pip for PySide6 if needed
tools/make_sample_media.sh           # fake movie drive in ~/vhs4all-media (takes ~1 min)
python3 -m vhs4all --windowed --media ~/vhs4all-media
```
Run the app from the **VM's own GNOME terminal** (it needs the VM's screen), or over SSH with
`export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 QT_QPA_PLATFORM=wayland` first, while you're logged in to GNOME on the VM console.

Keys: arrows, Enter = OK, Esc/Backspace = Back. Play a sample, press Right a few times, Esc after a
minute or so, then open it again to see "Keep watching / Start over".

To see it exactly as the Pi will: `scripts/run-kiosk.sh --media ~/vhs4all-media` (cage kiosk; from
GNOME it opens as a window, from a text console with Ctrl+Alt+F3 it takes the whole screen).

## 6. Using your real files
Copy one or two real exports into `~/vhs4all-media/Movies/` (VirtualBox shared folder, `scp -P 2222`,
or a USB stick passed through to the VM). The VM will decode H.264 in software; that's expected.
On the Pi 5 it's also software (no H.264 block) and has been fine for 1080p.

## Troubleshooting
- **Black video / stutter in mpv:** set `extra_args = ["--vo=x11"]` (or `["--profile=sw-fast"]`) under
  `[player]` in `~/.config/vhs4all/config.toml`, or turn off 3D acceleration.
- **"qt.qpa.plugin: could not find the Qt platform plugin wayland":** `sudo apt install qt6-wayland`.
- **App starts but keys do nothing:** click the window once (GNOME focus); on the Pi there's no desktop to steal focus.
- **Missing packages reported by dev-setup:** paste the list to Claude.
