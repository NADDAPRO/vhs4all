from vhs4all.tv import MockTv, parse_scan, port_address, port_of, tv_port_rows

# Trimmed `cec-ctl -S` from a real TV: the Pi on HDMI 3, a Roku on HDMI 5, and a
# device on HDMI 2 that answered without a name.
SCAN = """
System Information for device 0 (TV) from device 11 (Playback Device 3):
	Physical Address           : 0.0.0.0
	Primary Device Type        : TV
	OSD Name                   : Tx, OK, Rx, OK, Feature Abort
System Information for device 4 (Playback Device 1) from device 11 (Playback Device 3):
	Physical Address           : 5.0.0.0
	Primary Device Type        : Playback
	OSD Name                   : 'Roku Ultra 480'
System Information for device 8 (Playback Device 2) from device 11 (Playback Device 3):
	Physical Address           : 2.0.0.0
	Primary Device Type        : Playback
	OSD Name                   : Tx, OK, Rx, OK, Feature Abort
"""


def test_ports_and_addresses():
    assert port_of("3.0.0.0") == 3 and port_of("2.1.0.0") == 2 and port_of("") == 0
    assert port_address(5) == "5.0.0.0"


def test_parse_scan_skips_the_tv():
    devs = parse_scan(SCAN)
    assert [(d.port, d.name, d.kind) for d in devs] == [(2, "", "Playback"), (5, "Roku Ultra 480", "Playback")]


def test_rows_show_hdmi_1_to_5_and_mark_choice_and_self():
    rows = tv_port_rows(parse_scan(SCAN), chosen=1, own=3, scanned=True)
    ports = [r for r in rows if r["kind"] == "port"]
    assert [r["title"] for r in ports] == ["HDMI 1", "HDMI 2", "HDMI 3", "HDMI 4", "HDMI 5"]
    assert ports[0]["current"] and "Nothing answered" in ports[0]["detail"]
    assert ports[1]["detail"] == "Playback"
    assert ports[2]["own"] and ports[2]["detail"] == "This box (Home Movies)"
    assert ports[4]["detail"] == "Roku Ultra 480"
    assert rows[0]["kind"] == "rescan" and rows[0]["title"] == "Look for devices again"


def test_rows_before_scanning_have_no_guesses():
    rows = tv_port_rows([], chosen=2, own=0, scanned=False)
    assert [r["detail"] for r in rows if r["kind"] == "port"] == ["", "", "", ""]


def test_choice_is_a_port_not_a_name():
    tv = MockTv("1.0.0.0")
    tv.set_cable_port(5)
    assert tv.cable_pa == "5.0.0.0" and tv.cable_port == 5


def test_scan_is_offered_first_and_only_on_demand():
    rows = tv_port_rows([], chosen=1, own=3, scanned=False)
    assert rows[0]["kind"] == "rescan" and rows[0]["title"] == "Show what's on each input"
