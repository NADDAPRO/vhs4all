"""Wi-Fi: list networks, join one. NetworkManager (nmcli) on the Pi, a mock in the VM.

No Qt in here. Every call can block for seconds (a scan takes ~5-10 s), so the
UI runs them on a worker thread.

The kiosk user is allowed to change Wi-Fi through polkit
(deploy/50-vhs4all-networkmanager.rules, installed by deploy/provision.sh).
Only one Wi-Fi network is ever remembered: see NmcliWifi.connect.
"""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class Network:
    ssid: str
    signal: int              # 0-100
    secure: bool
    in_use: bool = False
    wpa3_only: bool = False  # every access point with this name refuses WPA2
    bands: frozenset = frozenset()   # "2.4" and/or "5": where its access points were heard


@dataclass
class WifiStatus:
    available: bool          # a Wi-Fi adapter exists and can be controlled
    connected: bool
    ssid: str = ""
    signal: int = 0
    device: str = ""
    note: str = ""           # one friendly line when something is off


@dataclass
class ConnectResult:
    ok: bool
    message: str
    detail: str = ""         # for the event log: security type and nmcli's own words, no password


class Wifi:
    name = "base"
    is_mock = False

    def status(self) -> WifiStatus:
        raise NotImplementedError

    def scan(self) -> list[Network]:
        raise NotImplementedError

    def connect(self, ssid: str, password: str = "", hidden: bool = False) -> ConnectResult:
        raise NotImplementedError


def _merge(nets: list[Network]) -> list[Network]:
    """One row per network name (several access points share a name in a big
    building): keep the strongest, connected first, then by signal."""
    best: dict[str, Network] = {}
    for n in nets:
        if not n.ssid:
            continue                      # hidden networks: use "Other network"
        cur = best.get(n.ssid)
        if cur is None:
            best[n.ssid] = n
        else:
            cur.in_use = cur.in_use or n.in_use
            cur.signal = max(cur.signal, n.signal)
            cur.secure = cur.secure or n.secure
            cur.wpa3_only = cur.wpa3_only and n.wpa3_only
            cur.bands = cur.bands | n.bands
    return sorted(best.values(), key=lambda n: (not n.in_use, -n.signal, n.ssid.lower()))


def is_wpa3_only(security: str) -> bool:
    """nmcli's SECURITY column: "WPA2 WPA3" takes both logins, a lone "WPA3" doesn't."""
    words = security.split()
    return "WPA3" in words and not {"WPA1", "WPA2", "802.1X"} & set(words)


def band_of(chan: str) -> str:
    """nmcli's CHAN column: 1-14 is the 2.4 GHz band, anything higher 5 GHz (or 6)."""
    try:
        c = int(chan)
    except ValueError:
        return ""
    return "2.4" if 1 <= c <= 14 else "5" if c > 14 else ""


def split_terse(line: str) -> list[str]:
    """Split one line of `nmcli -t` output: fields are separated by ':', and a
    ':' or '\\' inside a value is escaped with a backslash."""
    out, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def friendly_error(stderr: str) -> str:
    s = stderr.lower()
    if "secrets were required" in s or "802-1x" in s or "psk" in s and "invalid" in s \
            or "wrong password" in s or "authentication" in s:
        return "The password was not accepted. Check it and try again."
    if "no network with ssid" in s or "not found" in s:
        return "That network can't be found. Move closer or look for networks again."
    if "not authorized" in s or "insufficient privileges" in s or "permission" in s:
        return "This box isn't allowed to change Wi-Fi (setup problem: polkit rule missing)."
    if "timeout" in s or "timed out" in s:
        return "The network didn't answer in time. Try again."
    return "Could not connect. Check the password and try again."


class NmcliWifi(Wifi):
    """NetworkManager through its command line tool."""
    name = "nmcli"

    def __init__(self, nmcli: str = "nmcli"):
        self.nmcli = nmcli

    def _run(self, args: list[str], timeout: float = 20) -> subprocess.CompletedProcess | None:
        try:
            return subprocess.run([self.nmcli, *args], capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            log.error("nmcli %s failed: %s", args[:3], e)
            return None

    def _device(self) -> tuple[str, str]:
        """(wifi device name, its state) or ("", "")."""
        r = self._run(["-t", "-f", "DEVICE,TYPE,STATE", "device"], timeout=8)
        if r is None or r.returncode != 0:
            return "", ""
        for line in r.stdout.splitlines():
            f = split_terse(line)
            if len(f) >= 3 and f[1] == "wifi":
                return f[0], f[2]
        return "", ""

    def status(self) -> WifiStatus:
        dev, state = self._device()
        if not dev:
            return WifiStatus(False, False, note="Wi-Fi is not responding. If this stays, unplug the device for 10 seconds.")
        if state.startswith("unavailable"):
            return WifiStatus(False, False, device=dev, note="Wi-Fi is switched off.")
        for n in self._list(rescan=False):
            if n.in_use:
                return WifiStatus(True, True, n.ssid, n.signal, dev)
        return WifiStatus(True, False, device=dev)

    def _list(self, rescan: bool) -> list[Network]:
        r = self._run(["-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,CHAN", "device", "wifi", "list",
                       "--rescan", "yes" if rescan else "no"], timeout=40 if rescan else 10)
        if r is None or r.returncode != 0:
            return []
        nets = []
        for line in r.stdout.splitlines():
            f = split_terse(line)
            if len(f) < 4:
                continue
            try:
                sig = int(f[2])
            except ValueError:
                sig = 0
            sec = f[3].strip() not in ("", "--")
            band = band_of(f[4]) if len(f) > 4 else ""
            nets.append(Network(f[1], sig, sec, f[0].strip() == "*", is_wpa3_only(f[3]),
                                frozenset({band} - {""})))
        return _merge(nets)

    def scan(self) -> list[Network]:
        return self._list(rescan=True)

    def wifi_profiles(self) -> list[str]:
        """UUIDs of every saved Wi-Fi network."""
        r = self._run(["-t", "-f", "UUID,TYPE", "connection", "show"], timeout=10)
        if r is None or r.returncode != 0:
            return []
        out = []
        for line in r.stdout.splitlines():
            f = split_terse(line)
            if len(f) >= 2 and f[1] == "802-11-wireless":
                out.append(f[0])
        return out

    def active_profile(self) -> str:
        """UUID of the Wi-Fi network in use right now, or ""."""
        r = self._run(["-t", "-f", "UUID,TYPE", "connection", "show", "--active"], timeout=10)
        if r is None or r.returncode != 0:
            return ""
        for line in r.stdout.splitlines():
            f = split_terse(line)
            if len(f) >= 2 and f[1] == "802-11-wireless":
                return f[0]
        return ""

    def _profile_for(self, ssid: str, uuids) -> str:
        """UUID of the saved profile for this network name, or ""."""
        for u in uuids:
            r = self._run(["-g", "802-11-wireless.ssid", "connection", "show", "uuid", u], timeout=10)
            if r is not None and r.returncode == 0 and r.stdout.strip() == ssid:
                return u
        return ""

    def _rejoin(self, uuid: str, password: str, key_mgmt: str = "wpa-psk") -> subprocess.CompletedProcess | None:
        """Join a network that is saved already, with a (possibly new) password.

        `nmcli device wifi connect` can't update a profile that has no key-mgmt
        set, which is how Raspberry Pi Imager saves the first network ("property
        is missing"), so set the security fields on the profile and bring it up.
        key_mgmt matters: NetworkManager before 1.58 thinks a "wpa-psk" profile doesn't
        fit a WPA3-only network, so it would never rejoin by itself after a power cut.
        If that fails, put the old password back so the box keeps working."""
        old = None
        if password:
            g = self._run(["-s", "-g", "802-11-wireless-security.key-mgmt,802-11-wireless-security.psk",
                           "connection", "show", "uuid", uuid], timeout=10)
            if g is not None and g.returncode == 0:
                old = (g.stdout.splitlines() + ["", ""])[:2]
            m = self._run(["connection", "modify", "uuid", uuid,
                           "802-11-wireless-security.key-mgmt", key_mgmt,
                           "802-11-wireless-security.psk", password], timeout=15)
            if m is None or m.returncode != 0:
                return m
        r = self._run(["--wait", "45", "connection", "up", "uuid", uuid], timeout=60)
        if (r is None or r.returncode != 0) and old and old[1]:
            log.info("New password failed; restoring the old one")
            self._run(["connection", "modify", "uuid", uuid,
                       "802-11-wireless-security.key-mgmt", old[0] or "wpa-psk",
                       "802-11-wireless-security.psk", old[1]], timeout=15)
            self._run(["--wait", "45", "connection", "up", "uuid", uuid], timeout=60)
        return r

    def _make_permanent(self, uuid: str, password: str, wpa3_only: bool = False) -> None:
        """Make the joined network work after a reboot, for the whole machine.

        A profile created by a non-root user (the app runs as the kiosk user) is
        saved by NetworkManager as that user's private profile, with the password
        kept by "an agent" (the nmcli that asked) instead of in the profile. After
        a reboot no agent is running, so the box comes up with no Wi-Fi. So: no
        user restriction, password stored in the profile, connect automatically."""
        args = ["connection", "modify", "uuid", uuid,
                "connection.permissions", "",
                "connection.autoconnect", "yes"]
        if password:
            args += ["802-11-wireless-security.psk-flags", "0",
                     "802-11-wireless-security.psk", password]
            if wpa3_only:
                args += ["802-11-wireless-security.key-mgmt", "sae"]
        m = self._run(args, timeout=15)
        if m is None or m.returncode != 0:
            log.warning("Could not save Wi-Fi profile for after a reboot: %s",
                        m.stderr.strip() if m else "timeout")

    def _retry_on_24(self, ssid: str, password: str, existing: str, seen: str):
        """Second try, on the 2.4 GHz band only. Some buildings' 5 GHz access points never
        answer this Wi-Fi chip ("association rejected", status 16), and NetworkManager then
        reports it as a wrong password. 2.4 GHz is plenty for the videos; the setting stays
        with the saved network, so it also rejoins on 2.4 GHz after a power cut."""
        log.info("Joining %r failed (%s); trying again on 2.4 GHz only", ssid, seen)
        if existing:
            m = self._run(["connection", "modify", "uuid", existing, "802-11-wireless.band", "bg"],
                          timeout=15)
            if m is None or m.returncode != 0:
                return m
            return self._rejoin(existing, password)
        # The first try's profile (if nmcli kept one) is dropped by the caller on failure.
        for u in self.wifi_profiles():
            if self._profile_for(ssid, [u]):
                self._run(["connection", "delete", "uuid", u], timeout=15)
        args = ["connection", "add", "type", "wifi", "con-name", ssid, "ssid", ssid,
                "802-11-wireless.band", "bg"]
        if password:
            args += ["802-11-wireless-security.key-mgmt", "wpa-psk",
                     "802-11-wireless-security.psk", password]
        a = self._run(args, timeout=15)
        if a is None or a.returncode != 0:
            return a
        uuid = self._profile_for(ssid, self.wifi_profiles())
        if not uuid:
            return a
        return self._run(["--wait", "45", "connection", "up", "uuid", uuid], timeout=60)

    def _delete(self, uuids) -> None:
        for u in uuids:
            r = self._run(["connection", "delete", "uuid", u], timeout=15)
            if r is None or r.returncode != 0:
                log.warning("Could not forget Wi-Fi profile %s: %s", u, r.stderr.strip() if r else "")

    def connect(self, ssid: str, password: str = "", hidden: bool = False) -> ConnectResult:
        """Join a network and remember ONLY that one.

        One saved network on purpose: with two remembered networks in range, Wi-Fi
        can keep hopping between them. So after a successful join every other saved
        Wi-Fi network is forgotten. If the join fails, nothing old is forgotten (the
        box goes back to the network it had) and the failed attempt isn't kept.
        If this network was saved already (e.g. with an old password), nmcli
        updates it with the new password."""
        before = set(self.wifi_profiles())
        existing = self._profile_for(ssid, before)
        net = next((n for n in self._list(rescan=False) if n.ssid == ssid), None)
        wpa3_only = net is not None and net.wpa3_only
        seen = "not in the last scan" if net is None else \
            f"{'WPA3 only' if wpa3_only else 'password' if net.secure else 'open'}, signal {net.signal}%"
        if existing:
            r = self._rejoin(existing, password, "sae" if wpa3_only else "wpa-psk")
        else:
            args = ["--wait", "45", "device", "wifi", "connect", ssid]
            if password:
                args += ["password", password]
            if hidden:
                args += ["hidden", "yes"]
            r = self._run(args, timeout=60)
        if r is not None and r.returncode != 0 and not wpa3_only and net is not None \
                and net.bands == {"2.4", "5"}:
            r = self._retry_on_24(ssid, password, existing, seen)
            if r is not None and r.returncode == 0:
                seen += "; joined on 2.4 GHz after 5 GHz failed"
        if r is not None and r.returncode == 0:
            keep = self.active_profile()
            if keep:
                self._make_permanent(keep, password, wpa3_only)
                self._delete(u for u in self.wifi_profiles() if u != keep)
            log.info("Joined Wi-Fi %r; it is now the only saved network", ssid)
            return ConnectResult(True, f"Connected to {ssid}.", seen)
        # Failed: drop a profile this attempt created (wrong password), keep the old ones.
        self._delete(u for u in self.wifi_profiles() if u not in before)
        if r is None:
            return ConnectResult(False, "The network didn't answer in time. Try again.", f"{seen}; no answer")
        log.warning("Joining %r failed (%s): %s", ssid, r.returncode, r.stderr.strip())
        message = friendly_error(r.stderr)
        if wpa3_only:
            message += " (This network accepts WPA3 only.)"
        return ConnectResult(False, message, f"{seen}; {' '.join(r.stderr.split())[:200]}")


class MockWifi(Wifi):
    """Pretend networks for the dev VM. Any password of 8+ characters works."""
    name = "mock"
    is_mock = True

    def __init__(self, delay: float = 1.5):
        self.delay = delay
        self.current = "Building WiFi"
        self.nets = [
            Network("Building WiFi", 72, True),
            Network("Building-Guest", 64, False),
            Network("Room 214 Printer", 41, True, wpa3_only=True),
            Network("NETGEAR-5G", 30, True),
            Network("xfinitywifi", 18, False),
        ]

    def status(self) -> WifiStatus:
        for n in self.nets:
            if n.ssid == self.current:
                return WifiStatus(True, True, n.ssid, n.signal, "wlan0 (test)")
        return WifiStatus(True, False, device="wlan0 (test)")

    def scan(self) -> list[Network]:
        time.sleep(self.delay)
        return _merge([Network(n.ssid, n.signal, n.secure, n.ssid == self.current, n.wpa3_only) for n in self.nets])

    def connect(self, ssid: str, password: str = "", hidden: bool = False) -> ConnectResult:
        time.sleep(self.delay * 2)
        net = next((n for n in self.nets if n.ssid == ssid), None)
        if net is None and not hidden:
            return ConnectResult(False, "That network can't be found. Move closer or look for networks again.")
        if (net is None or net.secure) and len(password) < 8:
            return ConnectResult(False, "The password was not accepted. Check it and try again.")
        if net is None:
            self.nets.append(Network(ssid, 55, bool(password)))
        self.current = ssid
        return ConnectResult(True, f"Connected to {ssid}.")


def make_wifi(mode: str = "auto") -> Wifi:
    """auto: NetworkManager when it is installed and has a Wi-Fi adapter,
    otherwise the mock (so the VM never touches the PC's own network)."""
    if mode == "mock":
        return MockWifi()
    nm = shutil.which("nmcli")
    if mode == "nmcli":
        return NmcliWifi(nm or "nmcli")
    if nm:
        w = NmcliWifi(nm)
        if w._device()[0]:
            return w
    return MockWifi()


_SAFE_SSID = re.compile(r"^[\x20-\x7e -￿]{1,32}$")


def valid_ssid(ssid: str) -> bool:
    return bool(_SAFE_SSID.match(ssid)) and ssid.strip() != ""
