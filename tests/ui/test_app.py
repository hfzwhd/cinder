"""Runs the installed program itself. Needs a display, such as xvfb-run gives."""

import os
import subprocess
import time
from pathlib import Path

import pytest

pytest.importorskip("gi")

APP_ID = "io.github.hfzwhd.Cinder"
ROOT = Path(__file__).parents[2]


def test_version_option_needs_no_display(prefix):
    env = {k: v for k, v in os.environ.items() if "DISPLAY" not in k}

    result = subprocess.run(
        [prefix / "bin" / "cinder", "--version"], env=env, capture_output=True
    )

    version = (ROOT / "VERSION").read_text().strip()
    assert f"Cinder {version}" in result.stdout.decode()


@pytest.mark.usefixtures("tablet")
def test_window_opens_with_the_app_id(prefix):
    app = subprocess.Popen([prefix / "bin" / "cinder"])
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            assert app.poll() is None, "Cinder closed before its window opened"
            search = ["xdotool", "search", "--onlyvisible", "--class", f"^{APP_ID}$"]
            if subprocess.run(search, capture_output=True).returncode == 0:
                return
            time.sleep(0.2)
        pytest.fail("Cinder's window did not open")
    finally:
        app.terminate()
        app.wait(timeout=10)
