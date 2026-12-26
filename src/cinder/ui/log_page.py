from gi.repository import Adw, Gio, GLib, Gtk


@Gtk.Template(resource_path="/io/github/hfzwhd/Cinder/log_page.ui")
class LogPage(Adw.Bin):
    __gtype_name__ = "CinderLogPage"

    scroller = Gtk.Template.Child()
    view = Gtk.Template.Child()

    def __init__(self, window) -> None:
        super().__init__()
        self._window = window
        self._log = window.session.log
        self._buffer = self.view.get_buffer()
        self._buffer.set_text(self._log.text())
        self.view.connect("map", lambda _: self._scroll_to_end())
        # Entries come from the worker thread.
        self._log.add_listener(lambda entry: GLib.idle_add(self._append, entry))

    def _append(self, entry: str) -> bool:
        position = self.scroller.get_vadjustment()
        bottom = position.get_upper() - position.get_page_size()
        follow = position.get_value() >= bottom - 1
        self._buffer.insert(self._buffer.get_end_iter(), entry)
        if follow:
            self._scroll_to_end()
        return GLib.SOURCE_REMOVE

    def _scroll_to_end(self) -> None:
        end = self._buffer.get_end_iter()
        mark = self._buffer.create_mark("end", end, False)
        self.view.scroll_to_mark(mark, 0, False, 0, 0)

    @Gtk.Template.Callback()
    def on_copy_clicked(self, _button: Gtk.Button) -> None:
        self.get_clipboard().set(self._log.text())
        self._window.toast("Log copied")

    @Gtk.Template.Callback()
    def on_open_clicked(self, _button: Gtk.Button) -> None:
        file = Gio.File.new_for_path(str(self._log.path))
        Gtk.FileLauncher.new(file).launch(self._window, None, self._opened)

    def _opened(self, launcher: Gtk.FileLauncher, result: Gio.AsyncResult) -> None:
        try:
            launcher.launch_finish(result)
        except GLib.Error:
            self._window.toast(f"Couldn't open {self._log.path}")
