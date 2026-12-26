from gi.repository import Adw, GLib, Gtk

from cinder.core.snapshots import Snapshot
from cinder.ui.debloat_page import count
from cinder.ui.session import Tablet


@Gtk.Template(resource_path="/io/github/hfzwhd/Cinder/snapshots_page.ui")
class SnapshotsPage(Adw.Bin):
    __gtype_name__ = "CinderSnapshotsPage"

    stack = Gtk.Template.Child()
    group = Gtk.Template.Child()

    def __init__(self, window) -> None:
        super().__init__()
        self._window = window
        self._rows: list[Adw.ActionRow] = []

    def show_tablet(self, tablet: Tablet) -> None:
        for row in self._rows:
            self.group.remove(row)
        self._rows = [self._row(snapshot) for snapshot in tablet.snapshots]
        for row in self._rows:
            self.group.add(row)
        self.stack.set_visible_child_name("list" if self._rows else "empty")

    def _row(self, snapshot: Snapshot) -> Adw.ActionRow:
        when = snapshot.created.astimezone()
        row = Adw.ActionRow(
            use_markup=False,
            title=GLib.DateTime.new_from_unix_local(int(when.timestamp())).format(
                "%x %X"
            ),
            subtitle=f"Before: {snapshot.reason}, "
            f"{count(snapshot.change_count, 'change')}",
        )
        restore = Gtk.Button(label="Restore…", valign=Gtk.Align.CENTER)
        restore.connect("clicked", lambda _: self._window.review_restore(snapshot))
        delete = Gtk.Button(
            icon_name="user-trash-symbolic",
            tooltip_text="Delete",
            valign=Gtk.Align.CENTER,
            css_classes=["flat"],
        )
        delete.connect("clicked", lambda _: self._confirm_delete(snapshot))
        row.add_suffix(restore)
        row.add_suffix(delete)
        return row

    def _confirm_delete(self, snapshot: Snapshot) -> None:
        dialog = Adw.AlertDialog(
            heading="Delete This Snapshot?",
            body="You won't be able to put the tablet back to this moment.",
            close_response="cancel",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def respond(_dialog: Adw.AlertDialog, response: str) -> None:
            if response == "delete":
                self._window.session.delete_snapshot(snapshot)

        dialog.connect("response", respond)
        dialog.present(self._window)
