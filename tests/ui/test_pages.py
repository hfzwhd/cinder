import apks
import pytest

pytest.importorskip("gi")

from cinder.core.device import State
from cinder.core.play import PLAY_IDS


def commands(dialog):
    buffer = dialog.commands.get_buffer()
    return buffer.get_text(*buffer.get_bounds(), False).splitlines()


def test_device_page(app):
    page = app.window.stack.get_visible_child()  # shown without a click
    assert page is app.page("device")
    assert page.model.get_subtitle() == "Fire HD 10 (2021), KFTRWI"
    assert page.fire_os.get_subtitle() == "7.3.3.1"
    assert page.battery.get_subtitle() == "87%"
    assert page.packages.get_subtitle() == "206 installed, 0 turned off"


@pytest.mark.parametrize(
    ("devices", "state", "title"),
    [
        ("", State.NO_DEVICE, "No Tablet"),
        ("G0\tunauthorized", State.UNAUTHORISED, "Waiting for the Tablet"),
        (
            "G0\tno permissions (udev)",
            State.NO_PERMISSION,
            "No Permission to Use the Tablet",
        ),
        ("G0\toffline", State.OFFLINE, "The Tablet Isn't Answering"),
        ("G0\tdevice\nG1\tdevice", State.SEVERAL, "More Than One Device"),
    ],
)
def test_other_states(app, tablet, devices, state, title):
    tablet.set(devices=devices)
    app.wait(lambda: app.window.session.state is state)  # found by itself
    assert app.window.stack.get_visible_child_name() == "status"
    assert app.window.status.get_title() == title

    app.page("log")
    assert app.window.stack.get_visible_child_name() == "log"


def test_not_a_fire_tablet_is_read_once(app, tablet):
    tablet.set(props={"ro.product.manufacturer": "Google", "ro.product.model": "Pixel"})
    app.refresh()
    app.wait(lambda: app.window.session.state is State.NOT_FIRE)
    reads = tablet["commands"].count(["shell", "getprop"])
    app.settle(5)
    assert app.window.session.state is State.NOT_FIRE
    assert tablet["commands"].count(["shell", "getprop"]) == reads


def test_other_adb_is_only_replaced_when_asked(app, tablet, monkeypatch):
    from cinder.core import device

    monkeypatch.setattr(device, "running_server_protocol", lambda: 40)
    app.refresh()
    app.wait(lambda: app.window.session.state is State.OTHER_ADB)
    assert app.window.status_button.get_visible()
    assert ["kill-server"] not in tablet["commands"]

    monkeypatch.setattr(device, "running_server_protocol", lambda: 41)
    app.window.status_button.emit("clicked")
    app.wait(lambda: app.window.session.tablet is not None)
    assert ["kill-server"] in tablet["commands"]


def test_profile_preview_apply_and_restore(app, tablet):
    before = tablet["packages"]
    page = app.page("debloat")
    page.profiles.set_active_name("balanced")
    assert page.changes_label.get_label() == "27 changes"

    page.on_review_clicked(None)
    app.wait(lambda: app.dialog is not None)
    previewed = commands(app.dialog)
    assert len(previewed) == 27
    app.settle()
    assert tablet.changes == []  # nothing runs before Apply

    app.apply()
    assert [" ".join(["adb", *c]) for c in tablet.changes] == previewed
    assert len(tablet.disabled) == 27
    assert not page.changes_bar.get_revealed()

    app.page("snapshots")
    [snapshot] = app.window.session.tablet.snapshots
    assert snapshot.reason == "Balanced profile"
    app.window.review_restore(snapshot)
    app.apply()
    assert tablet["packages"] == before
    assert len(app.window.session.tablet.snapshots) == 2


def test_cancel_changes_nothing(app, tablet):
    page = app.page("debloat")
    page.profiles.set_active_name("minimal")
    page.on_review_clicked(None)
    app.wait(lambda: app.dialog is not None)
    app.dialog.cancel_button.emit("clicked")
    app.wait(lambda: app.dialog is None)
    assert tablet.changes == []


def test_single_app_and_protected_rows(app, tablet):
    page = app.page("debloat")
    assert not page._rows["com.android.systemui"].get_sensitive()
    assert not page._rows["com.amazon.redstone"].get_sensitive()

    page.profiles.set_active_name("minimal")
    page._rows["com.amazon.mp3"].set_active(False)
    assert page.profiles.get_active_name() == "custom"
    assert page.changes_label.get_label() == "10 changes"
    page.on_reset_clicked(None)
    page._rows["com.amazon.mp3"].set_active(False)
    page.on_review_clicked(None)
    app.apply()
    assert tablet.disabled == {"com.amazon.mp3"}


def test_failure_shows_the_banner_and_offers_restore(app, tablet):
    page = app.page("debloat")
    page.profiles.set_active_name("minimal")
    page.on_review_clicked(None)
    app.wait(lambda: app.dialog is not None)
    tablet.set(fail_on=commands(app.dialog)[2].split()[-1])
    app.apply()
    assert app.window.failure.get_revealed()
    assert "after 2 commands" in app.window.failure.get_title()
    assert len(tablet.disabled) == 2

    tablet.set(fail_on=None)
    app.window.on_restore_clicked(app.window.failure)
    app.apply()
    assert tablet.disabled == set()
    assert not app.window.failure.get_revealed()


def test_unsupported_tablet(app, tablet):
    tablet.set(props=tablet["props"] | {"ro.product.model": "KFONWI"})
    app.refresh()
    page = app.page("debloat")
    app.wait(lambda: page.unsupported.get_revealed())
    assert not page.profile_group.get_visible()
    assert len(page._rows) == 206
    assert not page._rows["com.android.systemui"].get_sensitive()


def test_window_stays_open_during_a_batch(app):
    app.window.session.batch_running = True
    app.application.activate_action("quit", None)
    app.settle(0.2)
    assert app.window.get_mapped()


def test_private_dns(app, tablet):
    page = app.page("apps")
    assert not page.dns_button.get_sensitive()
    page.dns_mode.set_selected(2)
    page.dns_host.set_text("1.1.1.1")
    assert not page.dns_button.get_sensitive()
    page.dns_host.set_text("dns.example.com")
    page.on_dns_clicked(None)
    app.apply()
    assert tablet["settings"]["private_dns_mode"] == "hostname"
    assert tablet["settings"]["private_dns_specifier"] == "dns.example.com"


def test_play_is_off_without_fingerprints(app):
    page = app.page("apps")
    assert page.add_button.get_sensitive()

    page._signers[PLAY_IDS[0]] = frozenset()
    page._show_play()
    assert not page.add_button.get_sensitive()
    assert not page.install_button.get_sensitive()


def test_play_install_and_remove(app, tablet, tmp_path):
    from gi.repository import Gio

    page = app.page("apps")
    signers = dict.fromkeys(PLAY_IDS, frozenset({apks.fingerprint(apks.GOOGLE)}))
    page._signers.update(signers)
    page._show_play()

    bad = apks.write_apk(tmp_path / "bad.apk", PLAY_IDS[0], [(apks.V2, apks.ATTACKER)])
    page._add([Gio.File.new_for_path(str(bad))])
    app.wait(lambda: not page._checking)
    assert not page._files.apks

    good = [apks.write_apk(tmp_path / f"{n}.apk", p) for n, p in enumerate(PLAY_IDS)]
    page._add([Gio.File.new_for_path(str(path)) for path in reversed(good)])
    app.wait(lambda: not page._checking)
    assert page.install_button.get_sensitive()
    page.on_install_clicked(None)
    app.apply()
    assert set(PLAY_IDS) <= set(tablet["packages"])
    assert "Family Link" in page.play_status.get_subtitle()
    assert [c[0] for c in tablet.changes] == ["install"] * 4

    app.wait(page.remove_button.get_visible)
    page.on_remove_clicked(None)
    app.apply()
    assert not set(PLAY_IDS) & set(tablet["packages"])


def test_closing_stops_the_adb_server_that_cinder_started(app, tablet):
    app.window.session.close()

    app.wait(lambda: ["kill-server"] in tablet["commands"])
