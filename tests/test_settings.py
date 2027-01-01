from pathlib import Path

from vhs4all.media import Prefs, auto_root, describe, find_media_folders
from vhs4all.wifi import MockWifi, _merge, Network, friendly_error, split_terse, valid_ssid


def test_split_terse():
    assert split_terse(r"*:Cafe\:Guest:72:WPA2") == ["*", "Cafe:Guest", "72", "WPA2"]
    assert split_terse(r" :back\\slash:5:") == [" ", "back\\slash", "5", ""]


def test_merge_networks():
    nets = _merge([Network("A", 30, True), Network("A", 70, True), Network("", 90, True),
                   Network("B", 10, False, in_use=True)])
    assert [(n.ssid, n.signal) for n in nets] == [("B", 10), ("A", 70)]


def test_mock_wifi():
    w = MockWifi(delay=0)
    assert w.status().connected
    assert not w.connect("NETGEAR-5G", "short").ok
    assert w.connect("NETGEAR-5G", "longenough").ok
    assert w.status().ssid == "NETGEAR-5G"
    assert not w.connect("Nope", "longenough").ok
    assert w.connect("Hidden one", "longenough", hidden=True).ok


def test_friendly_errors():
    assert "password" in friendly_error("Error: Connection activation failed: Secrets were required, but not provided.")
    assert "can't be found" in friendly_error("Error: No network with SSID 'x' found.")
    assert valid_ssid("Building WiFi") and not valid_ssid("") and not valid_ssid("x" * 33)


def _drive(root: Path, movies=("a.mp4",), photos=("p.jpg",)):
    for m in movies:
        (root / "Movies").mkdir(parents=True, exist_ok=True)
        (root / "Movies" / m).write_bytes(b"x")
    for p in photos:
        (root / "Photos").mkdir(parents=True, exist_ok=True)
        (root / "Photos" / p).write_bytes(b"x")


def test_auto_root_prefers_configured_then_finds_usb(tmp_path):
    media = tmp_path / "media"
    usb = media / "pi" / "SANDISK"          # like /media/<user>/<drive label>
    _drive(usb, movies=("a.mp4", "b.mkv", ".hidden.mp4"))
    configured = tmp_path / "configured"
    parents = [str(media)]
    assert auto_root(configured, parents=parents) == usb            # configured one is empty
    _drive(configured)
    assert auto_root(configured, parents=parents) == configured     # configured wins when it has media
    assert usb in find_media_folders(configured, parents=parents)
    d = describe(usb)
    assert (d.movies, d.photos) == (2, 1) and d.total_bytes > 0


def test_auto_root_nothing_found(tmp_path):
    assert auto_root(tmp_path / "x", parents=[str(tmp_path / "none")]) == tmp_path / "x"


def test_prefs_roundtrip_and_corrupt(tmp_path):
    p = Prefs(tmp_path)
    p.set("media_root", "/media/vhs4all")
    assert Prefs(tmp_path).get("media_root") == "/media/vhs4all"
    p.set("media_root", None)
    assert Prefs(tmp_path).get("media_root") is None
    (tmp_path / "settings.json").write_text("{oops")
    assert Prefs(tmp_path).get("media_root") is None


def test_diagnostics_collect_runs(tmp_path):
    from vhs4all import diagnostics
    _drive(tmp_path)
    facts = diagnostics.collect(None, MockWifi(delay=0), describe(tmp_path), "automatic", "Test mode",
                                wan_ip_url="")
    labels = {f.label for f in facts}
    assert {"Program", "System", "Wi-Fi", "Local address", "Internet", "Folder", "Contents"} <= labels
    assert all(f.status in ("", "ok", "warn", "bad") for f in facts)
    text, status = diagnostics.summary(facts)
    assert status in ("ok", "warn", "bad") and text
    assert diagnostics.human_duration(90061) == "1 day, 1 h"


def test_unlock_code_config(tmp_path):
    from vhs4all import config
    f = tmp_path / "c.toml"
    f.write_text('[settings]\nunlock_code = "up down up down ok"\nwifi = "mock"\n')
    c = config.load(f)
    assert c.unlock_code == ["up", "down", "up", "down", "ok"] and c.wifi_backend == "mock"
    f.write_text('[settings]\nunlock_code = "ok"\n')                 # too short: keep the default
    assert len(config.load(f).unlock_code) == 8


class _FakeNmcli:
    """Stands in for nmcli: saved profiles {uuid: ssid}, the active one, and a
    join that succeeds only with the right password. Profiles saved by Pi Imager
    have no key-mgmt, which `device wifi connect` can't update (like real nmcli)."""
    def __init__(self, saved, active, good_password="right", imager=()):
        self.saved = dict(saved)
        self.psk = {u: self_pw for u, self_pw in ((u, "right") for u in saved)}
        self.km = {u: ("" if u in imager else "wpa-psk") for u in saved}
        self.active = active
        self.good = good_password
        self.networks = ""          # what `device wifi list` prints
        self.permanent = set()      # system-wide profile with the password stored in it
        self.band = {}              # uuid -> "bg" when pinned to 2.4 GHz
        self.five_ghz_broken = False  # the building's 5 GHz access points never answer

    def run(self, args, timeout=0):
        from subprocess import CompletedProcess
        ok = lambda out="": CompletedProcess(args, 0, out, "")
        fail = lambda err: CompletedProcess(args, 4, "", err)
        if "list" in args:
            return ok(self.networks)
        if args[:3] == ["-t", "-f", "UUID,TYPE"]:
            uuids = [self.active] if "--active" in args else list(self.saved)
            return ok("".join(f"{u}:802-11-wireless\n" for u in uuids if u))
        if args[:2] == ["-g", "802-11-wireless.ssid"]:
            return ok(self.saved[args[-1]] + "\n")
        if args[:2] == ["-s", "-g"]:
            u = args[-1]
            return ok(f"{self.km[u]}\n{self.psk[u]}\n")
        if args[:2] == ["connection", "delete"]:
            self.saved.pop(args[3], None)
            return ok()
        if args[:2] == ["connection", "modify"]:
            u = args[3]
            props = dict(zip(args[4::2], args[5::2]))
            self.km[u] = props.get("802-11-wireless-security.key-mgmt", self.km[u])
            self.psk[u] = props.get("802-11-wireless-security.psk", self.psk[u])
            if "802-11-wireless.band" in props:
                self.band[u] = props["802-11-wireless.band"]
            if props.get("connection.permissions") == "" and props.get("802-11-wireless-security.psk-flags") == "0":
                self.permanent.add(u)
            return ok()
        if args[:2] == ["connection", "add"]:
            props = dict(zip(args[2::2], args[3::2]))
            u = f"add-{props['ssid']}"
            self.saved[u], self.km[u] = props["ssid"], props.get("802-11-wireless-security.key-mgmt", "")
            self.psk[u] = props.get("802-11-wireless-security.psk", "")
            self.band[u] = props.get("802-11-wireless.band", "")
            return ok()
        if "up" in args:
            u = args[-1]
            if self.five_ghz_broken and self.band.get(u) != "bg":
                return fail("Error: Connection activation failed: Secrets were required, but not provided.")
            if self.psk[u] != self.good:
                return fail("Error: Secrets were required, but not provided.")
            self.active = u
            return ok()
        if "connect" in args:
            ssid = args[args.index("connect") + 1]
            pw = args[args.index("password") + 1] if "password" in args else ""
            uuid = next((u for u, s_ in self.saved.items() if s_ == ssid), f"new-{ssid}")
            if self.km.get(uuid, "x") == "":
                return fail("Error: 802-11-wireless-security.key-mgmt: property is missing.")
            self.saved[uuid], self.psk[uuid], self.km[uuid] = ssid, pw, "wpa-psk"
            if pw != self.good or self.five_ghz_broken and self.band.get(uuid) != "bg":
                return fail("Error: Secrets were required, but not provided.")
            self.active = uuid
            return ok()
        raise AssertionError(args)


def _nm(fake):
    from vhs4all.wifi import NmcliWifi
    w = NmcliWifi()
    w._run = fake.run
    return w


def test_join_forgets_every_other_network():
    fake = _FakeNmcli({"u-home": "Home", "u-old": "OldPlace"}, active="u-home")
    assert _nm(fake).connect("Facility", "right").ok
    assert list(fake.saved.values()) == ["Facility"]


def test_failed_join_keeps_old_network_and_drops_attempt():
    fake = _FakeNmcli({"u-home": "Home"}, active="u-home")
    assert not _nm(fake).connect("Facility", "wrong").ok
    assert fake.saved == {"u-home": "Home"}


def test_retype_password_of_imager_network():
    # The first network, saved by Pi Imager, has no key-mgmt: still works.
    fake = _FakeNmcli({"u-home": "Home", "u-old": "OldPlace"}, active="u-home", imager={"u-home"})
    assert _nm(fake).connect("Home", "right").ok
    assert fake.saved == {"u-home": "Home"}


def test_wrong_new_password_keeps_the_old_one():
    fake = _FakeNmcli({"u-home": "Home"}, active="u-home", imager={"u-home"})
    assert not _nm(fake).connect("Home", "wrong").ok
    assert fake.psk["u-home"] == "right" and fake.saved == {"u-home": "Home"}


def test_wpa3_only_detection():
    from vhs4all.wifi import Network, _merge, is_wpa3_only
    assert is_wpa3_only("WPA3")
    assert not any(map(is_wpa3_only, ("WPA2 WPA3", "WPA2", "WPA1 WPA2", "WPA3 802.1X", "", "--")))
    # One access point of the building still takes WPA2: not WPA3-only.
    assert not _merge([Network("A", 30, True, wpa3_only=True), Network("A", 70, True)])[0].wpa3_only


def test_wpa3_only_network_is_saved_as_sae():
    # NetworkManager < 1.58 never rejoins a WPA3-only network from a wpa-psk profile.
    for saved in ({"u-home": "Home"}, {"u-fac": "Facility"}):       # new, and saved earlier as WPA2
        fake = _FakeNmcli(saved, active="")
        fake.networks = " :Facility:70:WPA3\n"
        assert _nm(fake).connect("Facility", "right").ok
        assert list(fake.saved.values()) == ["Facility"] and list(map(fake.km.get, fake.saved)) == ["sae"]


def test_mixed_network_stays_wpa_psk():
    fake = _FakeNmcli({"u-fac": "Facility"}, active="")
    fake.networks = " :Facility:70:WPA2 WPA3\n"
    assert _nm(fake).connect("Facility", "right").ok and fake.km["u-fac"] == "wpa-psk"


def test_failed_wpa3_join_restores_profile_and_says_so():
    fake = _FakeNmcli({"u-fac": "Facility"}, active="u-fac")
    fake.networks = "*:Facility:70:WPA3\n"
    r = _nm(fake).connect("Facility", "wrong")
    assert not r.ok and "WPA3 only" in r.message and "wrong" not in r.detail
    assert fake.km["u-fac"] == "wpa-psk" and fake.psk["u-fac"] == "right"


def test_joined_network_survives_a_reboot():
    # Created by the kiosk user, NetworkManager would keep it private with the
    # password held by nmcli only: after a reboot there'd be no Wi-Fi.
    fake = _FakeNmcli({"u-home": "Home"}, active="u-home")
    assert _nm(fake).connect("Facility", "right").ok
    assert fake.permanent == {"new-Facility"} and fake.psk["new-Facility"] == "right"
    fake = _FakeNmcli({"u-home": "Home"}, active="u-home", imager={"u-home"})
    assert _nm(fake).connect("Home", "right").ok
    assert fake.permanent == {"u-home"}


def test_join_falls_back_to_24ghz_when_5ghz_never_answers():
    # Seen at a facility: every 5 GHz access point rejected the Pi, 2.4 GHz worked.
    for saved in ({"u-home": "Home"}, {"u-home": "Home", "u-fac": "Facility"}):   # new, and saved
        fake = _FakeNmcli(saved, active="u-home")
        fake.five_ghz_broken = True
        fake.networks = " :Facility:74:WPA2:6\n :Facility:62:WPA2:36\n"
        r = _nm(fake).connect("Facility", "right")
        assert r.ok and "2.4 GHz" in r.detail
        assert list(fake.saved.values()) == ["Facility"] and list(map(fake.band.get, fake.saved)) == ["bg"]
        assert set(fake.saved) == fake.permanent


def test_no_24ghz_retry_when_only_one_band():
    fake = _FakeNmcli({"u-home": "Home"}, active="u-home")
    fake.five_ghz_broken = True
    fake.networks = " :Facility:62:WPA2:36\n"
    assert not _nm(fake).connect("Facility", "right").ok
    assert fake.saved == {"u-home": "Home"} and not fake.band


def test_bands_from_channel():
    from vhs4all.wifi import band_of
    assert [band_of(c) for c in ("1", "6", "14", "36", "157", "", "--")] == ["2.4", "2.4", "2.4", "5", "5", "", ""]
