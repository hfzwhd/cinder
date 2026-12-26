from gi.repository import Adw, Gtk


@Gtk.Template(resource_path="/io/github/hfzwhd/Cinder/window.ui")
class Window(Adw.ApplicationWindow):
    __gtype_name__ = "CinderWindow"
