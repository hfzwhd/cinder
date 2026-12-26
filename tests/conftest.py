import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import fake_adb

from cinder.core import runner
from cinder.core.adb import Adb, find_adb
from cinder.core.log import CommandLog

DATA = Path(__file__).parents[1] / "data" / "packages"


class Tablet:
    """The fake tablet, as a test sees it."""

    serial = fake_adb.SERIAL

    def __init__(self, path):
        self.path = path
        self.path.write_text(json.dumps(fake_adb.new_tablet()))

    def __getitem__(self, key):
        return json.loads(self.path.read_text())[key]

    def set(self, **values):
        self.path.write_text(json.dumps(json.loads(self.path.read_text()) | values))

    @property
    def disabled(self):
        return {p for p, enabled in self["packages"].items() if not enabled}

    @property
    def changes(self):
        """The commands that changed the tablet, without the ones that only read."""
        words = {"enable", "disable-user", "put", "delete", "install", "uninstall"}
        return [c for c in self["commands"] if words & set(c)]


@pytest.fixture
def tablet(tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    folder.mkdir()
    python = shutil.which("python3")
    adb = folder / "adb"
    adb.write_text(f'#!/bin/sh\nexec "{python}" "{fake_adb.__file__}" "$@"\n')
    adb.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder), prepend=":")
    monkeypatch.setenv("FAKE_TABLET", str(tmp_path / "tablet.json"))
    monkeypatch.setenv("ANDROID_ADB_SERVER_PORT", "1")  # nothing listens there
    monkeypatch.setattr(runner, "SAVE_SECONDS", 0)
    return Tablet(tmp_path / "tablet.json")


@pytest.fixture
def adb(tablet, tmp_path):
    return Adb(find_adb(), CommandLog(tmp_path / "commands.log"))
