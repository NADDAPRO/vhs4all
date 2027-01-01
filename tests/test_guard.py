"""The guard in conftest.py: tests must never reach the real remote, TV or network."""
import pytest
from conftest import _touched, forbidden

from vhs4all import config


@pytest.mark.parametrize("event, args", [
    ("open", ("/dev/input/event3", "r", 0)),
    ("open", ("/dev/lirc0", None, 2)),
    ("open", ("/dev/cec0", None, 2)),
    ("subprocess.Popen", ("/usr/bin/cec-ctl", ["cec-ctl", "--playback"], None, None)),
])
def test_real_hardware_is_recognised(event, args):
    assert forbidden(event, args)


def test_guard_is_active():
    with pytest.raises(PermissionError):
        open("/dev/input/event-test")
    assert _touched == ["/dev/input/event-test"]
    _touched.clear()


def test_the_boxs_own_settings_are_not_used():
    cfg = config.load(None)
    assert cfg.source_path is None and (cfg.tv_backend, cfg.wifi_backend) == ("mock", "mock")
