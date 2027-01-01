"""Bringing the TV to this box: the CEC side (no TV needed: _run is replaced)."""
import threading
import time

import pytest

from vhs4all.tv import CecTv, parse_adapter, tx_ok

SENT = "\tSequence: 5 Tx Timestamp: 12.3s\n"
NACK = SENT + "\tTx, Not Acknowledged (4), Max Retries\n"
REFUSED = "\nTransmit from Playback Device 1 to all (4 to 15):\nACTIVE_SOURCE (0x82):\n"


def adapter(pa, mask="0x0010"):
    return f"Driver Info:\n\tPhysical Address           : {pa}\n\tLogical Address Mask       : {mask}\n"


class FakeTv(CecTv):
    ADDRESS_WAIT = 0.3
    REPEAT_AFTER = 0.05

    def __init__(self, states):
        super().__init__("/dev/null", "1.0.0.0")
        self.states = list(states)
        self.sent = []

    def _run(self, *args, timeout=10):
        if not args:
            return self.states.pop(0) if len(self.states) > 1 else self.states[0]
        self.sent.append(args)
        if "--playback" in args:
            self.states = [adapter("2.0.0.0")]
            return self.states[0]
        if "--give-device-power-status" in args:
            return "    REPORT_POWER_STATUS (0x90):\n\tpwr-state: on (0x00)\n" + SENT
        return SENT

    def announced(self):
        return [a[-1] for a in self.sent if "--active-source" in a]


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    real = time.sleep
    monkeypatch.setattr("vhs4all.tv.time.sleep", lambda s: real(min(s, 0.02)))


def test_parse_adapter_and_tx():
    assert parse_adapter(adapter("3.0.0.0")) == ("3.0.0.0", True)
    assert parse_adapter(adapter("f.f.f.f", "0x0000")) == (None, False)
    assert tx_ok(SENT) and not tx_ok(NACK) and not tx_ok(REFUSED) and not tx_ok(None)


def test_normal_press_wakes_first_and_announces_twice():
    tv = FakeTv([adapter("2.0.0.0")])
    note = tv.switch_to_pi()
    assert "--image-view-on" in tv.sent[0]
    assert tv.announced() == ["phys-addr=2.0.0.0"] * 2
    assert "TV power: on" in note and not tv.address_lost


def test_tv_in_standby_gives_no_address_until_it_wakes():
    tv = FakeTv([adapter("f.f.f.f", "0x0000")] * 3 + [adapter("2.0.0.0")])
    tv.switch_to_pi()
    assert "--image-view-on" in tv.sent[0]
    assert tv.announced() == ["phys-addr=2.0.0.0"] * 2


def test_uses_the_port_the_box_is_on_now():
    tv = FakeTv([adapter("4.0.0.0")])
    tv.own_pa = "2.0.0.0"
    tv.switch_to_pi()
    assert tv.announced()[0] == "phys-addr=4.0.0.0" and tv.own_port == 4


def test_registers_again_when_the_kernel_lost_it():
    tv = FakeTv([adapter("2.0.0.0", "0x0000")])
    assert "registered again" in tv.switch_to_pi()
    assert len(tv.announced()) == 2


def test_no_address_at_start_is_not_remembered_as_one():
    tv = FakeTv([adapter("f.f.f.f", "0x0000")])
    tv._run = lambda *a, **k: adapter("f.f.f.f", "0x0000")
    tv.setup()
    assert tv.own_pa is None and tv.own_port == 0


@pytest.mark.parametrize("reply, lost", [(SENT, True), (NACK, False)])
def test_gives_up_and_only_an_answering_tv_means_a_lost_address(reply, lost):
    tv = FakeTv([adapter("f.f.f.f", "0x0000")])
    real = tv._run
    tv._run = lambda *a, **k: reply if "--image-view-on" in a else real(*a, **k)
    assert "GAVE UP" in tv.switch_to_pi()
    assert tv.address_lost is lost and tv.announced() == [] and not tv.announced_ok


def test_announced_ok_after_a_normal_press():
    tv = FakeTv([adapter("2.0.0.0")])
    tv.switch_to_pi()
    assert tv.announced_ok


def test_back_to_tv_stops_the_repeat():
    tv = FakeTv([adapter("2.0.0.0")])
    tv.REPEAT_AFTER = 5
    out = []
    t = threading.Thread(target=lambda: out.append(tv.switch_to_pi()))
    t.start()
    while not tv.announced():
        time.sleep(0.01)
    tv.switch_to_cable()
    t.join(2)
    assert "not repeated" in out[0] and tv.announced() == ["phys-addr=2.0.0.0", "phys-addr=1.0.0.0"]
