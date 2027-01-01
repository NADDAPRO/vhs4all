"""deploy/kiosk-session.sh: when the app dies, cage must close too, so systemd restarts both."""
import os
import subprocess
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "kiosk-session.sh"


def exe(path: Path, text: str):
    path.write_text(text)
    path.chmod(0o755)


def test_dead_app_closes_cage_despite_the_screen_view_loop(tmp_path):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    exe(bin_ / "wlr-randr", "#!/bin/sh\n")
    exe(bin_ / "tailscale", "#!/bin/sh\necho 127.0.0.1\n")
    exe(bin_ / "wayvnc", "#!/bin/sh\nexec sleep 20\n")
    exe(bin_ / "app", "#!/bin/sh\nexit 7\n")
    # Like the real one: runs the session, and stays until told to stop.
    exe(bin_ / "cage", f'#!/bin/bash\ntrap "echo closed; exit 0" TERM\n{SCRIPT} &\nwhile :; do sleep 0.1; done\n')
    env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", VHS4ALL_PYTHON=str(bin_ / "app"),
               VHS4ALL_RETRY_DELAY="1")
    out = open(tmp_path / "out", "w+")
    t0 = time.monotonic()
    p = subprocess.Popen([str(bin_ / "cage")], env=env, stdout=out, stderr=out, start_new_session=True)
    try:
        assert p.wait(timeout=10) == 0
    finally:
        try:
            os.killpg(p.pid, 9)
        except ProcessLookupError:
            pass
    assert time.monotonic() - t0 >= 1           # an app that dies at once isn't retried at full speed
    out.seek(0)
    text = out.read()
    assert "closed" in text and "the app ended (code 7)" in text
