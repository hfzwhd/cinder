"""Starts the application."""

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio, GLib  # noqa: E402

from cinder import APP_ID  # noqa: E402
from cinder.core.adb import AdbError, find_adb  # noqa: E402


class Application(Adw.Application):
    def __init__(self, version: str) -> None:
        super().__init__(
            application_id=APP_ID,
            resource_base_path="/io/github/hfzwhd/Cinder",
        )
        self._version = version
        self.add_main_option(
            "version",
            ord("v"),
            GLib.OptionFlags.NONE,
            GLib.OptionArg.NONE,
            "Show the versions of Cinder and adb",
            None,
        )

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        self.set_accels_for_action("window.close", ["<Control>w"])

    def do_activate(self) -> None:
        # The template needs the resource bundle that main() registers.
        from cinder.ui.window import Window

        window = self.get_active_window() or Window(application=self)
        window.present()

    def do_handle_local_options(self, options: GLib.VariantDict) -> int:
        if not options.contains("version"):
            return -1  # carry on and open the window

        print(f"Cinder {self._version}")
        try:
            adb = find_adb()
        except AdbError as error:
            print(f"adb: {error}")
            return 1
        print(f"adb {adb.version} ({adb.path})")
        return 0


def main(argv: list[str], pkgdatadir: Path) -> int:
    # Desktops match a window to its icon by this name.
    GLib.set_prgname(APP_ID)

    resource = Gio.Resource.load(str(pkgdatadir / "cinder.gresource"))
    Gio.resources_register(resource)
    version = (pkgdatadir / "VERSION").read_text().strip()
    return Application(version).run(argv)
