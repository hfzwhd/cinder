"""Runs the real window in this process, with the fake tablet behind it."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


@pytest.fixture(scope="session")
def prefix(tmp_path_factory):
    """Cinder, built and installed by Meson."""
    build = tmp_path_factory.mktemp("build")
    prefix = tmp_path_factory.mktemp("prefix")
    subprocess.run(["meson", "setup", f"--prefix={prefix}", build, ROOT], check=True)
    subprocess.run(["meson", "install", "-C", build], check=True)
    return prefix


@pytest.fixture(scope="session")
def pkgdatadir(prefix):
    from gi.repository import Gio

    import cinder.main  # noqa: F401  (chooses the GTK version)

    folder = prefix / "share" / "cinder"
    Gio.resources_register(Gio.Resource.load(str(folder / "cinder.gresource")))
    return folder


class App:
    """Drives the window the way a person would."""

    def __init__(self, application):
        from gi.repository import GLib

        self._context = GLib.MainContext.default()
        self.application = application
        self.window = None

    def wait(self, condition, seconds=15):
        deadline = time.monotonic() + seconds
        while not condition():
            assert time.monotonic() < deadline, "Nothing happened in time"
            self._context.iteration(False)
            time.sleep(0.001)

    def settle(self, seconds=0.4):
        end = time.monotonic() + seconds
        self.wait(lambda: time.monotonic() > end)

    def refresh(self):
        session = self.window.session
        session.refresh()
        self.wait(lambda: not session._looking)

    def page(self, name):
        names = [page[0] for page in self.window.pages]
        self.window.show_page(names.index(name))
        self.settle(0.3)
        return self.window.pages[names.index(name)][3]

    @property
    def dialog(self):
        return self.window.get_visible_dialog()

    def apply(self):
        self.wait(lambda: self.dialog is not None)
        self.dialog.apply_button.emit("clicked")
        self.wait(lambda: self.dialog is None or not hasattr(self.dialog, "stack"))
        self.wait(
            lambda: self.window.session.tablet and not self.window.session._looking
        )


@pytest.fixture(scope="session")
def application(pkgdatadir):
    from gi.repository import Gio

    from cinder.main import Application

    application = Application("0", pkgdatadir)
    application.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    application.register(None)
    return application


@pytest.fixture
def app(application, tablet, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    # GTK carries on after an error in a callback, so a test has to look for them.
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *error: errors.append(error))
    application.activate()
    app = App(application)
    app.window = application.get_active_window()
    app.wait(lambda: app.window.session.state is not None)
    yield app
    app.window.session.batch_running = False
    app.window.destroy()
    app.window.session.close()
    app.settle(0.1)
    assert not errors
