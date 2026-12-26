"""Builds and installs Cinder with Meson, then runs the installed copy.

These need a display. Without a desktop, run them with xvfb-run.
"""

import os
import subprocess
import time
from pathlib import Path

import pytest

pytest.importorskip("gi")

APP_ID = "io.github.hfzwhd.Cinder"
ROOT = Path(__file__).parents[2]


@pytest.fixture(scope="session")
def cinder(tmp_path_factory):
    build = tmp_path_factory.mktemp("build")
    prefix = tmp_path_factory.mktemp("prefix")
    subprocess.run(["meson", "setup", f"--prefix={prefix}", build, ROOT], check=True)
    subprocess.run(["meson", "install", "-C", build], check=True)
    return prefix / "bin" / "cinder"


def test_version_option_needs_no_display(cinder):
    env = {k: v for k, v in os.environ.items() if "DISPLAY" not in k}

    result = subprocess.run([cinder, "--version"], env=env, capture_output=True)

    version = (ROOT / "VERSION").read_text().strip()
    assert f"Cinder {version}" in result.stdout.decode()


def test_window_opens_with_the_app_id(cinder):
    app = subprocess.Popen([cinder])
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
