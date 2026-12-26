from gi.repository import Adw, GLib, Gtk

from cinder.ui.session import Tablet

MODELS = {"KFTRWI": "Fire HD 10 (2021)"}


@Gtk.Template(resource_path="/io/github/hfzwhd/Cinder/device_page.ui")
class DevicePage(Adw.PreferencesPage):
    __gtype_name__ = "CinderDevicePage"

    model = Gtk.Template.Child()
    fire_os = Gtk.Template.Child()
    serial = Gtk.Template.Child()
    supported = Gtk.Template.Child()
    battery = Gtk.Template.Child()
    storage = Gtk.Template.Child()
    packages = Gtk.Template.Child()

    def show_tablet(self, tablet: Tablet) -> None:
        device = tablet.device
        name = MODELS.get(device.model)
        self.model.set_subtitle(f"{name}, {device.model}" if name else device.model)
        self.fire_os.set_subtitle(device.fire_os or "Unknown")
        self.serial.set_subtitle(device.serial)
        self.supported.set_subtitle(
            "Available for this tablet"
            if tablet.data
            else "Not available for this model and Fire OS version"
        )
        self.battery.set_subtitle(
            "Unknown"
            if device.battery_percent is None
            else f"{device.battery_percent}%"
        )
        if device.storage_free is None or device.storage_total is None:
            self.storage.set_subtitle("Unknown")
        else:
            free = GLib.format_size(device.storage_free)
            total = GLib.format_size(device.storage_total)
            self.storage.set_subtitle(f"{free} free of {total}")
        states = tablet.states.enabled.values()
        off = sum(not enabled for enabled in states)
        self.packages.set_subtitle(f"{len(states)} installed, {off} turned off")
