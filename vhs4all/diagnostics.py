"""Read-only health facts for the Settings > Status page, and for SSH:

    python3 -m vhs4all.diagnostics          # same facts, as text
    python3 -m vhs4all.diagnostics --json

No Qt in here. collect() takes a few seconds (internet checks), so the UI runs
it on a worker thread. Nothing here changes anything.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import random
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

from . import __version__
from .config import REPO_DIR

HEARTBEAT_FILE = Path(tempfile.gettempdir()) / "vhs4all-heartbeat.json"   # tmpfs: no SD wear


@dataclass
class Fact:
    section: str
    label: str
    value: str
    status: str = ""          # "ok", "warn", "bad" or "" (just information)


# --- small helpers ------------------------------------------------------

def _run(cmd: list[str], timeout: float = 4) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip().strip("\x00")
    except OSError:
        return None


def human_bytes(n: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("bytes", "KB", "MB") else f"{n:.1f} {unit}"
        n /= 1000
    return str(n)


def human_duration(seconds: float) -> str:
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if d:
        return f"{d} day{'s' if d != 1 else ''}, {h} h"
    if h:
        return f"{h} h {m} min"
    if m:
        return f"{m} min"
    return f"{s} s"


def app_version() -> str:
    v = __version__
    if (REPO_DIR / ".git").exists():
        g = _run(["git", "-C", str(REPO_DIR), "describe", "--always", "--dirty", "--tags"], 3)
        if g:
            v += f" ({g.strip()})"
    return v


def os_name() -> str:
    pretty = ""
    for line in (_read("/etc/os-release") or "").splitlines():
        if line.startswith("PRETTY_NAME="):
            pretty = line.split("=", 1)[1].strip().strip('"')
    return pretty or platform.system()


def device_model() -> str:
    m = _read("/proc/device-tree/model")
    if m:
        return m
    prod = _read("/sys/class/dmi/id/product_name") or ""
    if "virtualbox" in prod.lower():
        return "VirtualBox virtual machine"
    return prod or platform.machine()


def lan_addresses() -> list[tuple[str, str]]:
    """[(interface, IPv4)], skipping loopback and Tailscale."""
    out = _run(["ip", "-o", "-4", "addr", "show"])
    addrs = []
    if out:
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[2] == "inet":
                dev, ip = parts[1], parts[3].split("/")[0]
                if dev != "lo" and not dev.startswith("tailscale"):
                    addrs.append((dev, ip))
    if not addrs:
        try:      # no packet is sent: this only asks the kernel which address it would use
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("192.0.2.1", 80))
                addrs.append(("", s.getsockname()[0]))
        except OSError:
            pass
    return addrs


def internet_ok(host: str = "1.1.1.1", port: int = 443, timeout: float = 3) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


VIDEO_EXT = {".mkv", ".mp4", ".m4v", ".mov", ".avi"}


def drive_check(folders, rng=random) -> str:
    """"ok", "missing" or "error". Lists the movie/photo folders and reads 64 KB
    from a random spot in a random movie, so a drive that is going flaky (read
    errors, vanished files) shows up, not just one that is unplugged. The random
    spot keeps the answer from coming out of the page cache."""
    folders = [Path(f) for f in folders]
    present = [f for f in folders if f.is_dir()]
    if not present:
        return "missing"
    try:
        files = []
        for f in present:
            files += [p for p in f.rglob("*") if p.suffix.lower() in VIDEO_EXT or p.suffix.lower() in
                      {".jpg", ".jpeg", ".png"}]
            if len(files) > 2000:
                break
        if not files:
            return "ok"                 # an empty drive reads fine; the library screen says "no movies"
        p = rng.choice(files)
        size = p.stat().st_size
        with open(p, "rb") as fh:
            fh.seek(rng.randrange(max(1, size - 65536)) if size > 65536 else 0)
            fh.read(65536)
        return "ok"
    except OSError:
        return "error"


def status_rows(st: dict) -> list[dict]:
    """The Home screen strip, in words that can be read out over the phone.
    state: "ok", "bad" or "" (not checked yet). "Outside access" only once
    Tailscale is installed."""
    def row(label, ok, good, bad):
        if ok is None:
            return {"label": label, "text": "…", "state": ""}
        return {"label": label, "text": good if ok else bad, "state": "ok" if ok else "bad"}
    drive = st.get("drive")
    rows = [row("Wi-Fi", st.get("wifi"), "OK", "Off"),
            row("Internet", st.get("internet"), "OK", "No"),
            {"label": "Movie drive", "state": "" if drive is None else ("ok" if drive == "ok" else "bad"),
             "text": {None: "…", "ok": "OK", "missing": "Not found", "error": "Read error",
                      "stuck": "Not responding"}.get(drive, "?")}]
    if st.get("remote") is not None:
        rows.append(row("Outside access", st.get("remote"), "OK", "Off"))
    return rows


def dns_ok(name: str = "example.com") -> bool:
    try:
        socket.getaddrinfo(name, 443)
        return True
    except OSError:
        return False


def wan_ip(url: str, timeout: float = 4) -> str | None:
    if not url:
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "vhs4all"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            ip = r.read(64).decode("ascii", "replace").strip()
        return ip if ip and len(ip) <= 45 else None
    except Exception:
        return None


def tailscale() -> tuple[str, str]:
    """(value, status)"""
    if not shutil.which("tailscale"):
        return "Tailscale not installed", ""
    out = _run(["tailscale", "status", "--json"], 5)
    if not out:
        return "Not running", "bad"
    try:
        st = json.loads(out)
    except ValueError:
        return "Unknown", "warn"
    state = st.get("BackendState", "?")
    ips = (st.get("Self") or {}).get("TailscaleIPs") or []
    ip4 = next((i for i in ips if ":" not in i), "")
    if state == "Running":
        return f"Tailscale on  {ip4}".strip(), "ok"
    if state == "NeedsLogin":
        return "Needs login (remote help is OFF)", "bad"
    return state, "warn"


def uptime_seconds() -> float | None:
    u = _read("/proc/uptime")
    try:
        return float(u.split()[0]) if u else None
    except ValueError:
        return None


def clock_synced() -> bool | None:
    out = _run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"])
    return None if out is None else out.strip() == "yes"


def cpu_temp() -> float | None:
    t = _read("/sys/class/thermal/thermal_zone0/temp")
    try:
        return int(t) / 1000 if t else None
    except ValueError:
        return None


def throttled() -> tuple[str, str] | None:
    """Raspberry Pi power/heat flags from the firmware."""
    out = _run(["vcgencmd", "get_throttled"])
    if not out or "=" not in out:
        return None
    try:
        v = int(out.split("=", 1)[1].strip(), 16)
    except ValueError:
        return None
    if v & 0x1:
        return "Power supply too weak right now!", "bad"
    if v & 0x4:
        return "Slowed down (too hot or weak power)", "bad"
    if v & 0x10000:
        return "Power dipped since start-up (check the power supply)", "warn"
    if v & 0x40000 or v & 0x20000:
        return "Got hot since start-up", "warn"
    return "OK", "ok"


def memory() -> tuple[int, int] | None:
    info = {}
    for line in (_read("/proc/meminfo") or "").splitlines():
        k, _, v = line.partition(":")
        if v.strip().endswith("kB"):
            info[k] = int(v.split()[0]) * 1024
    if "MemTotal" in info and "MemAvailable" in info:
        return info["MemAvailable"], info["MemTotal"]
    return None


# --- heartbeat ------------------------------------------------------------

def write_heartbeat(data: dict) -> None:
    """Written by the app every 30 s from the UI thread: if it gets old, the UI froze."""
    data = {"time": time.time(), "pid": os.getpid(), "version": __version__, **data}
    tmp = HEARTBEAT_FILE.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, HEARTBEAT_FILE)
    except OSError:
        pass


def _pid_alive(pid: int) -> bool:
    if pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except (OSError, TypeError, ValueError):
        return False


def read_heartbeat() -> dict | None:
    try:
        return json.loads(HEARTBEAT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# --- everything --------------------------------------------------------------

def collect(cfg=None, wifi=None, media=None, media_mode: str = "", tv_name: str = "",
            app_started: float | None = None, wan_ip_url: str | None = None) -> list[Fact]:
    """All the facts, grouped by section. Takes a few seconds."""
    F: list[Fact] = []
    add = lambda sec, label, value, status="": F.append(Fact(sec, label, value, status))

    # This box
    add("This box", "Program", f"VHS4all {app_version()}")
    add("This box", "System", os_name())
    add("This box", "Device", device_model())
    add("This box", "Network name", socket.gethostname())
    up = uptime_seconds()
    if up is not None:
        add("This box", "Turned on for", human_duration(up))
    if app_started:
        add("This box", "Program running", human_duration(time.time() - app_started))
    synced = clock_synced()
    now = time.strftime("%a %b %-d, %-I:%M %p")
    add("This box", "Clock", now + ("" if synced is None else ("  (set from internet)" if synced else "  (NOT synced)")),
        "" if synced is None else ("ok" if synced else "warn"))

    # Network
    if wifi is not None:
        try:
            ws = wifi.status()
            if ws.connected:
                add("Network", "Wi-Fi", f"{ws.ssid}   (signal {ws.signal}%)" + ("   [test mode]" if wifi.is_mock else ""),
                    "ok" if ws.signal >= 40 else "warn")
            else:
                add("Network", "Wi-Fi", ws.note or "Not connected", "bad")
        except Exception as e:      # never let a diagnostics bug hide the rest
            add("Network", "Wi-Fi", f"Unknown ({e})", "warn")
    addrs = lan_addresses()
    add("Network", "Local address", ",  ".join(f"{ip} ({dev})" if dev else ip for dev, ip in addrs) or "None",
        "ok" if addrs else "bad")
    net = internet_ok()
    dns = dns_ok() if net else False
    if net and dns:
        add("Network", "Internet", "Yes", "ok")
    elif net:
        add("Network", "Internet", "Partly (names don't look up: DNS problem)", "warn")
    else:
        add("Network", "Internet", "No", "bad")
    url = wan_ip_url if wan_ip_url is not None else getattr(cfg, "wan_ip_url", "https://api.ipify.org")
    if net and url:
        add("Network", "Internet address", wan_ip(url) or "Unknown")
    ts, ts_status = tailscale()
    add("Network", "Outside access", ts, ts_status)

    # Movie drive
    if media is not None:
        found = media.movies or media.photos
        add("Movie drive", "Folder", str(media.path) + (f"   ({media_mode})" if media_mode else ""),
            "ok" if found else "bad")
        add("Movie drive", "Contents", f"{media.movies} movies, {media.photos} photos" if found
            else "No Movies or Photos folder here", "ok" if found else "bad")
        if media.total_bytes:
            add("Movie drive", "Free space", f"{human_bytes(media.free_bytes)} of {human_bytes(media.total_bytes)}")

    # Health
    hb = read_heartbeat()
    if hb:
        age = time.time() - hb.get("time", 0)
        alive = _pid_alive(hb.get("pid", 0))
        add("Health", "Screen last answered", f"{human_duration(age)} ago" + ("" if alive else "  (program not running)"),
            "ok" if age < 120 and alive else "bad")
    th = throttled()
    if th:
        add("Health", "Power", *th)
    t = cpu_temp()
    if t is not None:
        add("Health", "Temperature", f"{t:.0f} °C", "ok" if t < 70 else ("warn" if t < 80 else "bad"))
    mem = memory()
    if mem:
        avail, total = mem
        add("Health", "Memory free", f"{human_bytes(avail)} of {human_bytes(total)}",
            "ok" if avail > 300e6 else "warn")
    try:
        du = shutil.disk_usage("/")
        add("Health", "System disk free", f"{human_bytes(du.free)} of {human_bytes(du.total)}",
            "ok" if du.free > 1e9 else "warn")
    except OSError:
        pass
    if tv_name:
        add("Health", "TV control", tv_name)
    return F


def summary(facts: list[Fact]) -> tuple[str, str]:
    """One line for the top of the Status page, and its status."""
    bad = [f for f in facts if f.status == "bad"]
    warn = [f for f in facts if f.status == "warn"]
    if bad:
        return "Needs attention: " + ", ".join(f.label for f in bad), "bad"
    if warn:
        return "Mostly OK. Check: " + ", ".join(f.label for f in warn), "warn"
    return "Everything looks OK", "ok"


def main(argv: list[str] | None = None) -> int:
    from . import config as config_mod
    from .media import Prefs, auto_root, describe
    from .wifi import make_wifi

    ap = argparse.ArgumentParser(prog="python3 -m vhs4all.diagnostics")
    ap.add_argument("--config")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    cfg = config_mod.load(args.config)
    chosen = Prefs(cfg.state_dir).get("media_root")
    root = Path(chosen) if chosen else auto_root(cfg.media_root, cfg.movies_subdir, cfg.photos_subdir)
    facts = collect(cfg, make_wifi(cfg.wifi_backend), describe(root, cfg.movies_subdir, cfg.photos_subdir),
                    "chosen in Settings" if chosen else "automatic",
                    "Test mode (no TV control)" if cfg.tv_backend != "cec" else f"HDMI-CEC ({cfg.cec_device})")
    if args.json:
        print(json.dumps([asdict(f) for f in facts], indent=1))
        return 0
    mark = {"ok": "  ok ", "warn": "  !  ", "bad": " XX  ", "": "     "}
    section = None
    for f in facts:
        if f.section != section:
            section = f.section
            print(f"\n{section}")
        print(f"{mark[f.status]}{f.label:<26}{f.value}")
    print("\n" + summary(facts)[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
