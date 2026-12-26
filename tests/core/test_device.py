import pytest

from cinder.core import device
from cinder.core.device import State, find_tablet, parse_devices, read_device


@pytest.mark.parametrize(
    ("rows", "state"),
    [
        ("", State.NO_DEVICE),
        ("G000\tdevice", State.CONNECTED),
        ("G000\tunauthorized", State.UNAUTHORISED),
        ("G000\toffline", State.OFFLINE),
        (
            "G000\tno permissions (user in plugdev group; are your udev rules wrong?)",
            State.NO_PERMISSION,
        ),
        ("G000\tdevice\nG111\tdevice", State.SEVERAL),
        ("emulator-5554\tdevice\n192.168.1.5:5555\tdevice", State.NO_DEVICE),
        ("emulator-5554\tdevice\nG000\tdevice", State.CONNECTED),
    ],
)
def test_states(rows, state):
    output = f"* daemon started successfully\nList of devices attached\n{rows}\n\n"
    assert parse_devices(output).state is state


def test_other_adb_server_is_left_alone(adb, tablet, monkeypatch):
    monkeypatch.setattr(device, "running_server_protocol", lambda: 40)

    assert find_tablet(adb).state is State.OTHER_ADB
    assert tablet["commands"] == []


def test_same_adb_server_is_used(adb, tablet, monkeypatch):
    monkeypatch.setattr(device, "running_server_protocol", lambda: 41)
    assert find_tablet(adb).serial == tablet.serial


def test_read_device(adb, tablet):
    found = read_device(adb, tablet.serial)

    assert found.model == "KFTRWI"
    assert found.fire_os == "7.3.3.1"  # not the "7.0" of ro.build.version.fireos
    assert found.is_fire_tablet
    assert found.android_sdk == 28
    assert found.battery_percent == 87
    assert found.storage_total == 25110856 * 1024
    assert found.storage_free == 10345640 * 1024


def test_other_android_devices_are_not_fire_tablets(adb, tablet):
    tablet.set(props={"ro.product.manufacturer": "Google", "ro.product.model": "Pixel"})
    assert not read_device(adb, tablet.serial).is_fire_tablet


def test_fire_tv_is_not_a_fire_tablet(adb, tablet):
    tablet.set(props={"ro.product.manufacturer": "Amazon", "ro.product.model": "AFTMM"})
    assert not read_device(adb, tablet.serial).is_fire_tablet
