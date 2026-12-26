from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from cinder.core.play import (
    PLAY_IDS,
    PLAY_PACKAGES,
    PlayError,
    PlayFiles,
    PlayPackage,
    installed_play,
    load_signers,
    signers_known,
)
from cinder.core.runner import Batch, install_steps, settings_steps, uninstall_steps
from cinder.core.settings import (
    DNS_HOST,
    DNS_MIN_SDK,
    DNS_MODE,
    dns_settings,
    is_hostname,
    settings_differences,
)
from cinder.ui.session import Tablet

DNS_MODES = ("opportunistic", "off", "hostname")


@Gtk.Template(resource_path="/io/github/hfzwhd/Cinder/apps_page.ui")
class AppsPage(Adw.PreferencesPage):
    __gtype_name__ = "CinderAppsPage"

    play_group = Gtk.Template.Child()
    add_button = Gtk.Template.Child()
    play_status = Gtk.Template.Child()
    install_button = Gtk.Template.Child()
    remove_button = Gtk.Template.Child()
    dns_group = Gtk.Template.Child()
    dns_button = Gtk.Template.Child()
    dns_mode = Gtk.Template.Child()
    dns_host = Gtk.Template.Child()

    def __init__(self, window) -> None:
        super().__init__()
        self._window = window
        self._tablet: Tablet | None = None
        self._signers = load_signers(window.session.pkgdatadir / "play-signers.json")
        self._files = PlayFiles(self._signers)
        self._checking = 0
        self._rows = {package.id: self._add_row(package) for package in PLAY_PACKAGES}

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", lambda _, files, _x, _y: self._add(files.get_files()))
        self.add_controller(drop)
        window.connect("destroy", lambda _: self._files.close())

    def show_tablet(self, tablet: Tablet) -> None:
        self._tablet = tablet
        self._show_play()
        can_set = tablet.device.android_sdk >= DNS_MIN_SDK
        self.dns_group.set_sensitive(can_set)
        mode = tablet.settings[DNS_MODE]
        self.dns_mode.set_selected(DNS_MODES.index(mode) if mode in DNS_MODES else 0)
        self.dns_host.set_text(tablet.settings[DNS_HOST] or "")
        self.on_dns_changed()

    # Google Play

    def _add_row(self, package: PlayPackage) -> tuple[Adw.ActionRow, Gtk.Image]:
        row = Adw.ActionRow(title=package.label, subtitle=package.advice)
        check = Gtk.Image(icon_name="object-select-symbolic", visible=False)
        check.add_css_class("success")
        page = Gtk.Button(label="Download Page", valign=Gtk.Align.CENTER)
        page.connect(
            "clicked",
            lambda _: Gtk.UriLauncher.new(package.page).launch(self._window),
        )
        row.add_suffix(check)
        row.add_suffix(page)
        self.play_group.add(row)
        return row, check

    def _installed(self) -> list[str]:
        return installed_play(self._tablet.states.enabled) if self._tablet else []

    def _show_play(self) -> None:
        known = signers_known(self._signers)
        installed = self._installed()
        added = [p for p in installed if p in self._tablet.third_party]
        ready = sum(package in self._files.apks for package in PLAY_IDS)
        for package in PLAY_PACKAGES:
            row, check = self._rows[package.id]
            apk = self._files.apks.get(package.id)
            check.set_visible(apk is not None)
            row.set_subtitle(
                f"Ready, version {apk.version}, signed by Google"
                if apk
                else package.advice
            )

        title, subtitle = "Not installed", f"{ready} of 4 files are ready"
        if self._checking:
            subtitle = "Checking files…"
        if not known:
            subtitle = (
                "Cinder doesn't have Google's certificate fingerprints yet, "
                "so it can't check any files"
            )
        if installed:
            title = "Installed" if len(installed) == 4 else "Partly installed"
            subtitle = (
                "Family Link can't supervise this tablet, and its accounts don't "
                "work in every Google app"
                if len(installed) == 4
                else f"{len(installed)} of 4 Google apps are on the tablet"
            )
        self.play_status.set_title(title)
        self.play_status.set_subtitle(subtitle)
        self.add_button.set_sensitive(known and len(installed) < 4)
        self.install_button.set_visible(len(installed) < 4)
        self.install_button.set_sensitive(self._files.complete and not self._checking)
        self.remove_button.set_visible(bool(added))

    def _add(self, files: list[Gio.File]) -> bool:
        if not self.add_button.get_sensitive():
            return False
        for file in files:
            if path := file.get_path():
                self._checking += 1
                self._window.session.call(
                    lambda path=Path(path): self._files.add(path),
                    lambda _: self._checked(""),
                    lambda error: self._checked(
                        str(error)
                        if isinstance(error, PlayError)
                        else f"The check failed: {error}"
                    ),
                )
        self._show_play()
        return True

    def _checked(self, problem: str) -> None:
        self._checking -= 1
        if problem:
            self._window.toast(problem)
        if self._tablet:
            self._show_play()

    @Gtk.Template.Callback()
    def on_add_clicked(self, _button: Gtk.Button) -> None:
        apk = Gtk.FileFilter(name="Android apps")
        apk.add_suffix("apk")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(apk)
        dialog = Gtk.FileDialog(title="Add Google Play Files", filters=filters)
        dialog.open_multiple(self._window, None, self._on_files_chosen)

    def _on_files_chosen(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            files = dialog.open_multiple_finish(result)
        except GLib.Error:
            return  # cancelled
        self._add(list(files))

    @Gtk.Template.Callback()
    def on_install_clicked(self, _button: Gtk.Button) -> None:
        batch = Batch("Install Google Play", install_steps(self._files.in_order()))
        self._window.review(
            batch, "Google Play is installed. Restart the tablet before you open it"
        )

    @Gtk.Template.Callback()
    def on_remove_clicked(self, _button: Gtk.Button) -> None:
        added = [p for p in self._installed() if p in self._tablet.third_party]
        batch = Batch("Remove Google Play", uninstall_steps(added))
        self._window.review(batch, "Google Play is removed")

    # Private DNS

    def _dns_changes(self) -> dict[str, str | None]:
        """What would change, or nothing if the server name isn't usable."""
        mode = DNS_MODES[self.dns_mode.get_selected()]
        host = self.dns_host.get_text().strip()
        if mode == "hostname" and not is_hostname(host):
            return {}
        current = self._tablet.settings
        if mode == "opportunistic" and current[DNS_MODE] is None:
            return {}  # Android is automatic until something is set
        return settings_differences(dns_settings(mode, host), current)

    @Gtk.Template.Callback()
    def on_dns_changed(self, *_args) -> None:
        own = DNS_MODES[self.dns_mode.get_selected()] == "hostname"
        self.dns_host.set_visible(own)
        host = self.dns_host.get_text().strip()
        if own and host and not is_hostname(host):
            self.dns_host.add_css_class("error")
        else:
            self.dns_host.remove_css_class("error")
        self.dns_button.set_sensitive(bool(self._tablet and self._dns_changes()))

    @Gtk.Template.Callback()
    def on_dns_clicked(self, _button: Gtk.Button) -> None:
        batch = Batch("Private DNS", settings_steps(self._dns_changes()))
        self._window.review(batch, "Private DNS is changed")
