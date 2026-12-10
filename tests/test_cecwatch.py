from vhs4all.cecwatch import Watch, below

# What a Vizio TV sent when its remote switched Roku (HDMI 5) -> HDMI 1 -> this box (HDMI 3)
VIZIO = """Driver Info:
	Driver Name                : vc4_hdmi
	Physical Address           : 3.0.0.0
Received from TV to all (0 to 15): ROUTING_CHANGE (0x80):
	orig-phys-addr: 5.0.0.0
	new-phys-addr: 1.0.0.0
Event: State Change: PA: f.f.f.f, LA mask: 0x0000, Conn Info: no
Event: State Change: PA: 3.0.0.0, LA mask: 0x0800, Conn Info: yes
Received from TV to all (0 to 15): ROUTING_CHANGE (0x80):
	orig-phys-addr: 1.0.0.0
	new-phys-addr: 3.0.0.0
Received from TV to Playback Device 3 (0 to 11): USER_CONTROL_PRESSED (0x44):
	ui-cmd: select (0x00)
"""


def run(text, w=None):
    w = w or Watch()
    states = []
    for line in text.splitlines():
        if w.feed(line):
            states.append(w.on_screen)
    return w, states


def test_vizio_switches():
    w, states = run(VIZIO)
    assert w.own == "3.0.0.0"
    assert states == [None, False, True] or states == [False, True]
    assert w.on_screen is True


def test_unknown_until_told():
    w = Watch("3.0.0.0")
    assert w.on_screen is None          # the app treats this as "on screen"
    w.feed("Received from Playback Device 1 to all (4 to 15): ACTIVE_SOURCE (0x82):")
    w.feed("\tphys-addr: 5.0.0.0")
    assert w.on_screen is False
    w.feed("Transmitted by Playback Device 3 to all (11 to 15): ACTIVE_SOURCE (0x82):")
    w.feed("\tphys-addr: 3.0.0.0")
    assert w.on_screen is True


def test_other_messages_dont_count():
    w = Watch("3.0.0.0")
    w.feed("Received from TV to all (0 to 15): REPORT_PHYSICAL_ADDR (0x84):")
    w.feed("\tphys-addr: 0.0.0.0")
    assert w.on_screen is None


def test_below():
    assert below("3.0.0.0", "3.0.0.0")
    assert below("3.1.0.0", "3.0.0.0")
    assert not below("3.0.0.0", "1.0.0.0")
    assert not below("3.0.0.0", "0.0.0.0")      # the TV's own tuner / apps
    assert not below("3.0.0.0", "3.1.0.0")
