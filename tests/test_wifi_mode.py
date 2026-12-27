"""deploy/vhs4all-wifi.sh: the switch between WPA2, WPA3 and a USB adapter."""
import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "deploy" / "vhs4all-wifi.sh"


def run(tmp_path, mode, kernel="6.18.50+rpt-rpi-2712"):
    conf = tmp_path / "vhs4all-brcmfmac.conf"
    env = {**os.environ, "VHS4ALL_WIFI_CONF": str(conf), "VHS4ALL_KERNEL": kernel,
           "VHS4ALL_SYS_NET": str(tmp_path / "net")}
    r = subprocess.run(["bash", str(SCRIPT), mode], env=env, capture_output=True, text=True)
    active = [x for x in conf.read_text().splitlines() if not x.startswith("#")] if conf.exists() else []
    return r, active


def test_wpa3_and_back(tmp_path):
    assert run(tmp_path, "wpa3")[1] == ["options brcmfmac feature_disable=0x282000"]
    assert run(tmp_path, "keep")[1] == ["options brcmfmac feature_disable=0x282000"]   # provision.sh again
    assert run(tmp_path, "wpa2")[1] == ["options brcmfmac feature_disable=0x2282000"]
    assert "already set" in run(tmp_path, "wpa2")[0].stdout


def test_wpa2_bits_follow_the_kernel(tmp_path):
    assert run(tmp_path, "wpa2", "6.12.47+rpt")[1] == ["options brcmfmac feature_disable=0x682000"]
    r, active = run(tmp_path, "wpa2", "7.4.1+rpt")
    assert r.returncode == 0 and "WPA3 may stay on" in r.stderr
    assert active == ["options brcmfmac feature_disable=0x282000"]


def test_older_install_and_fresh_box_become_wpa2(tmp_path):
    assert run(tmp_path, "keep")[1] == ["options brcmfmac feature_disable=0x2282000"]
    (tmp_path / "vhs4all-brcmfmac.conf").write_text("options brcmfmac feature_disable=0x82000\n")
    assert run(tmp_path, "keep")[1] == ["options brcmfmac feature_disable=0x2282000"]


def _adapter(tmp_path, name, driver):
    drv = tmp_path / "drivers" / driver
    drv.mkdir(parents=True)
    dev = tmp_path / "net" / name
    (dev / "wireless").mkdir(parents=True)
    (dev / "device").mkdir()
    (dev / "device" / "driver").symlink_to(drv)


def test_usb_needs_a_working_adapter(tmp_path):
    _adapter(tmp_path, "wlan0", "brcmfmac")
    r, active = run(tmp_path, "usb")
    assert r.returncode == 1 and active == []
    _adapter(tmp_path, "wlan1", "mt7921u")
    r, active = run(tmp_path, "usb")
    assert r.returncode == 0 and active == ["blacklist brcmfmac"]


def test_unknown_option_changes_nothing(tmp_path):
    r, active = run(tmp_path, "wep")
    assert r.returncode == 2 and active == []
