from gi.repository import Adw, GObject, Gtk

from cinder.core.packages import (
    CATEGORIES,
    PROFILES,
    Package,
    differences,
    protected_packages,
)
from cinder.core.runner import Batch, package_steps
from cinder.ui.session import Tablet


def count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


@Gtk.Template(resource_path="/io/github/hfzwhd/Cinder/debloat_page.ui")
class DebloatPage(Adw.Bin):
    __gtype_name__ = "CinderDebloatPage"

    unsupported = Gtk.Template.Child()
    changes_bar = Gtk.Template.Child()
    changes_label = Gtk.Template.Child()
    page = Gtk.Template.Child()
    profile_group = Gtk.Template.Child()
    profiles = Gtk.Template.Child()

    def __init__(self, window) -> None:
        super().__init__()
        self._window = window
        self._tablet: Tablet | None = None
        self._groups: list[Adw.PreferencesGroup] = []
        self._rows: dict[str, Adw.SwitchRow] = {}
        self._updating = False

    def show_tablet(self, tablet: Tablet) -> None:
        """Show the tablet's real state. Choices that weren't applied are dropped."""
        self._tablet = tablet
        for group in self._groups:
            self.page.remove(group)
        self._groups.clear()
        self._rows.clear()

        self.unsupported.set_revealed(tablet.data is None)
        self.profile_group.set_visible(tablet.data is not None)
        installed = tablet.states.enabled
        if tablet.data:
            listed = [p for p in tablet.data.packages.values() if p.id in installed]
            for category in CATEGORIES:
                self._add_group(category, [p for p in listed if p.category == category])
        else:
            self._add_group(
                "All apps and services",
                [Package(p, p, "", frozenset(), False, "") for p in installed],
            )
        self._select(None)

    def _add_group(self, title: str, packages: list[Package]) -> None:
        protected = protected_packages(self._tablet.data, self._tablet.states)
        packages.sort(key=lambda p: (p.id in protected, p.label.casefold()))
        group = Adw.PreferencesGroup(title=title)
        for package in packages:
            row = Adw.SwitchRow(use_markup=False, title=package.label)
            row.set_subtitle(package.note)
            row.set_tooltip_text(package.id)
            if package.id in protected:
                row.set_sensitive(False)
                row.add_prefix(Gtk.Image(icon_name="channel-secure-symbolic"))
            row.connect("notify::active", self._on_switch)
            group.add(row)
            self._rows[package.id] = row
        if packages:
            self.page.add(group)
            self._groups.append(group)

    def _wanted(self) -> dict[str, bool]:
        return {package: row.get_active() for package, row in self._rows.items()}

    def _changes(self) -> dict[str, bool]:
        return differences(self._wanted(), self._tablet.states.enabled)

    def _select(self, profile: str | None) -> None:
        """Start from the tablet's state and turn off what the profile lists."""
        off = self._tablet.data.profile(profile) if profile else frozenset()
        self._updating = True
        for package, row in self._rows.items():
            enabled = self._tablet.states.enabled[package]
            row.set_active(enabled and package not in off)
        self.profiles.set_active_name(profile or "custom")
        self._updating = False
        self._show_changes()

    def _show_changes(self) -> None:
        changes = self._changes()
        self.changes_label.set_label(count(len(changes), "change"))
        self.changes_bar.set_revealed(bool(changes))

    def _on_switch(self, _row: Adw.SwitchRow, _property: GObject.ParamSpec) -> None:
        if self._updating:
            return
        self._updating = True
        self.profiles.set_active_name("custom")
        self._updating = False
        self._show_changes()

    @Gtk.Template.Callback()
    def on_profile_changed(self, *_args) -> None:
        name = self.profiles.get_active_name()
        # "Custom" keeps the switches as they are, as a place to start from.
        if self._tablet and not self._updating and name in PROFILES:
            self._select(name)

    @Gtk.Template.Callback()
    def on_reset_clicked(self, _button: Gtk.Button) -> None:
        self._select(None)

    @Gtk.Template.Callback()
    def on_review_clicked(self, _button: Gtk.Button) -> None:
        changes = self._changes()
        name = self.profiles.get_active_name()
        profile = name if name in PROFILES else None
        title = f"{name.capitalize()} profile" if profile else "Chosen apps"
        batch = Batch(title, package_steps(changes), profile=profile)
        self._window.review(batch, f"{count(len(changes), 'change')} applied")
