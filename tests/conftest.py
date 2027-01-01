"""Keep the tests away from the machine they run on. On a real box they would otherwise
read /etc/vhs4all/config.toml (TV control on), rewrite the plugged-in receiver's buttons
and stop the family's remote."""
import importlib
import os
import sys
import tempfile
from pathlib import Path

import pytest

# A few files in /tmp get their names when the modules load: give the tests their own.
_private = tempfile.TemporaryDirectory(prefix="vhs4all-tests-")
_normal, tempfile.tempdir = tempfile.gettempdir(), _private.name
for _name in ("remote", "diagnostics", "app"):
    try:
        importlib.import_module(f"vhs4all.{_name}")
    except ImportError:              # app: no PySide6 here, its tests are skipped
        pass
tempfile.tempdir = _normal

from vhs4all import cecwatch, config, media  # noqa: E402

DEVICES = ("/dev/input", "/dev/lirc", "/dev/cec", "/dev/uinput")
COMMANDS = {"cec-ctl", "ir-ctl", "ir-keytable", "nmcli", "systemctl", "reboot", "poweroff", "sudo"}
_touched: list[str] = []


def forbidden(event: str, args: tuple) -> str | None:
    """What a Python audit event would do to the real machine, or None if it is harmless."""
    if event in ("open", "os.listdir", "os.scandir"):
        path = os.fsdecode(args[0]) if isinstance(args[0], (str, bytes, os.PathLike)) else ""
        if path.startswith(DEVICES):
            return path
    elif event == "subprocess.Popen":
        command = os.path.basename(os.fsdecode(args[0] or args[1][0]))
        if command in COMMANDS:
            return command
    return None


def _guard(event, args):
    what = forbidden(event, args)
    if what:
        _touched.append(what)        # the app may swallow the error, so the test fails below too
        raise PermissionError(f"a test tried to use the real {what}")


sys.addaudithook(_guard)


@pytest.fixture(autouse=True)
def not_this_machine(tmp_path, monkeypatch):
    monkeypatch.delenv("VHS4ALL_CONFIG", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(config, "DEFAULT_PATHS", [])        # built-in defaults: pretend TV and remote
    load = config.load

    def load_mocked(path=None):
        cfg = load(path)
        if path is None:
            cfg.wifi_backend = "mock"
        return cfg
    monkeypatch.setattr(config, "load", load_mocked)
    monkeypatch.setattr(media, "USUAL_ROOTS", [])
    monkeypatch.setattr(cecwatch.read_state, "__defaults__", (tmp_path / "no-tv-watcher.json",))
    _touched.clear()
    yield
    assert not _touched, f"the test tried to use the real {', '.join(_touched)}"
