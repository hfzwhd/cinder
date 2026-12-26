from gi.repository import Adw, Gio, GLib, Gtk

from cinder.core.device import State
from cinder.core.runner import Batch, Outcome, restore_batch
from cinder.core.snapshots import Snapshot
from cinder.ui.apps_page import AppsPage
from cinder.ui.batch_dialog import BatchDialog
from cinder.ui.debloat_page import DebloatPage
from cinder.ui.device_page import DevicePage
from cinder.ui.log_page import LogPage
from cinder.ui.session import Session
from cinder.ui.snapshots_page import SnapshotsPage

STATUS = {
    None: ("tablet-symbolic", "Looking for Your Tablet", ""),
    State.NO_DEVICE: (
        "tablet-symbolic",
        "No Tablet",
        "Plug in your Fire tablet with a data cable.\n\nIf it stays like this, turn on "
        "USB debugging in the tablet's Developer Options.",
    ),
    State.UNAUTHORISED: (
        "changes-prevent-symbolic",
        "Waiting for the Tablet",
        "Tap Allow on the tablet's USB debugging prompt.",
    ),
    State.OTHER_ADB: (
        "utilities-terminal-symbolic",
        "Another adb Is Running",
        "A different version of adb is already running on this computer. Cinder can "
        "restart it with its own. Other programs that use adb will be disconnected.",
    ),
    State.NO_PERMISSION: (
        "changes-prevent-symbolic",
        "No Permission to Use the Tablet",
        "This computer needs USB rules for Android devices. Install the package "
        "android-sdk-platform-tools-common on Ubuntu or Debian, android-udev on Arch, "
        "or android-tools on Fedora. Then unplug the tablet and plug it in again.",
    ),
    State.OFFLINE: (
        "dialog-warning-symbolic",
        "The Tablet Isn't Answering",
        "Unplug the tablet and plug it in again.",
    ),
    State.SEVERAL: (
        "dialog-warning-symbolic",
        "More Than One Device",
        "Unplug the other Android devices. Cinder works on one tablet at a time.",
    ),
    State.NOT_FIRE: (
        "dialog-warning-symbolic",
        "Not a Fire Tablet",
        "Cinder only works on Amazon Fire tablets.",
    ),
}


@Gtk.Template(resource_path="/io/github/hfzwhd/Cinder/window.ui")
class Window(Adw.ApplicationWindow):
    __gtype_name__ = "CinderWindow"

    toasts = Gtk.Template.Child()
    split_view = Gtk.Template.Child()
    sidebar = Gtk.Template.Child()
    content_page = Gtk.Template.Child()
    heading = Gtk.Template.Child()
    failure = Gtk.Template.Child()
    stack = Gtk.Template.Child()
    status = Gtk.Template.Child()
    status_button = Gtk.Template.Child()

    def __init__(self, session: Session, **kwargs) -> None:
        super().__init__(**kwargs)
        self.session = session
        self._failed: Outcome | None = None

        refresh = Gio.SimpleAction.new("refresh", None)
        refresh.connect("activate", lambda *_: session.refresh())
        self.add_action(refresh)

        self.pages = [
            ("device", "Device", "tablet-symbolic", DevicePage()),
            ("debloat", "Debloat", "edit-clear-all-symbolic", DebloatPage(self)),
            ("apps", "Apps", "view-app-grid-symbolic", AppsPage(self)),
            (
                "snapshots",
                "Snapshots",
                "document-open-recent-symbolic",
                SnapshotsPage(self),
            ),
            ("log", "Log", "utilities-terminal-symbolic", LogPage(self)),
        ]
        for name, title, icon, page in self.pages:
            self.stack.add_named(page, name)
            content = Gtk.Box(spacing=12)
            content.append(Gtk.Image(icon_name=icon))
            content.append(Gtk.Label(label=title))
            self.sidebar.append(Gtk.ListBoxRow(child=content))
        self.sidebar.select_row(self.sidebar.get_row_at_index(0))

        self._changed = session.connect("changed", lambda _: self._update())
        self.connect("close-request", self._on_close_request)
        self._update()

    def show_page(self, index: int) -> None:
        self.sidebar.select_row(self.sidebar.get_row_at_index(index))
        self._show_selected()

    def toast(self, message: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=message, use_markup=False))

    def review(self, batch: Batch, finished: str) -> None:
        """Show a batch's commands. They run only once the user presses Apply."""
        BatchDialog(self.session, batch, lambda o: self._done(o, finished)).present(
            self
        )

    def review_restore(self, snapshot: Snapshot) -> None:
        tablet = self.session.tablet
        if tablet is None:
            self.toast("Connect the tablet to restore it")
            return
        batch = restore_batch(snapshot, tablet.states, tablet.settings, tablet.data)
        if batch.steps or batch.skipped:
            self.review(batch, "The tablet is back to how it was")
        else:
            self._clear_failure()
            self.toast("The tablet already matches this snapshot")

    def _done(self, outcome: Outcome, finished: str) -> None:
        if outcome.succeeded:
            self._clear_failure()
            self.toast(finished)
            return
        self._failed = outcome
        title = outcome.problem.splitlines()[0]
        if outcome.failed:
            name = outcome.failed.package or outcome.failed.command
            title = f"Stopped at {name}, after {outcome.done} commands. {title}"
        self.failure.set_title(GLib.markup_escape_text(title))
        self.failure.set_revealed(True)

    def _clear_failure(self) -> None:
        self._failed = None
        self.failure.set_revealed(False)

    def _update(self) -> None:
        tablet = self.session.tablet
        for *_, page in self.pages:
            if tablet and hasattr(page, "show_tablet"):
                page.show_tablet(tablet)
        self.heading.set_subtitle(
            f"Fire tablet {tablet.device.model}" if tablet else ""
        )
        # Without an entry the tablet is ready, so the status isn't shown.
        icon, title, text = STATUS.get(self.session.state, STATUS[None])
        if self.session.error:
            icon, title = "dialog-warning-symbolic", "Couldn't Read the Tablet"
            text = self.session.error
        self.status.set_icon_name(icon)
        self.status.set_title(title)
        self.status.set_description(GLib.markup_escape_text(text))
        other_adb = not self.session.error and self.session.state is State.OTHER_ADB
        self.status_button.set_label("Use Cinder's adb")
        self.status_button.set_visible(other_adb)
        self._show_selected()

    def _show_selected(self) -> None:
        name, title, _, _ = self.pages[self.sidebar.get_selected_row().get_index()]
        self.content_page.set_title(title)
        self.heading.set_title(title)
        # The log helps most when there is a problem, so it is always there.
        ready = self.session.tablet is not None or name == "log"
        self.stack.set_visible_child_name(name if ready else "status")

    def _on_close_request(self, _window: Gtk.Window) -> bool:
        if self.session.batch_running:
            self.toast("Wait until the changes are finished")
            return True
        self.session.disconnect(self._changed)
        return False

    @Gtk.Template.Callback()
    def on_row_activated(self, *_args) -> None:
        self._show_selected()
        self.split_view.set_show_content(True)

    @Gtk.Template.Callback()
    def on_status_clicked(self, _button: Gtk.Button) -> None:
        self.session.use_own_adb()

    @Gtk.Template.Callback()
    def on_restore_clicked(self, _banner: Adw.Banner) -> None:
        if self._failed:
            self.review_restore(self._failed.snapshot)
