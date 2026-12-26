import json
from dataclasses import replace

import fake_adb
import pytest
from conftest import DATA

from cinder.core.adb import AdbError
from cinder.core.device import read_device
from cinder.core.packages import (
    ALWAYS_PROTECTED,
    CATEGORIES,
    PROFILES,
    DataError,
    PackageStates,
    differences,
    find_data,
    load_data,
    protected_packages,
    read_states,
)


@pytest.fixture
def data():
    return load_data(DATA / "KFTRWI-7.json")


@pytest.fixture
def device(adb, tablet):
    return read_device(adb, tablet.serial)


@pytest.mark.parametrize("path", sorted(DATA.glob("*.json")), ids=lambda p: p.stem)
def test_shipped_data(path):
    data = load_data(path)  # checks the format and that no profile is unsafe

    assert path.stem == f"{data.model}-{data.fire_os}"
    assert data.profile("minimal") < data.profile("balanced")
    assert data.profile("balanced") < data.profile("aggressive")
    assert {p.category for p in data.packages.values()} == set(CATEGORIES)
    for package in data.packages.values():
        assert package.label and package.note, package.id


def test_every_recorded_package_is_classified(data, tablet):
    assert set(data.packages) == set(tablet["packages"])


@pytest.mark.parametrize(
    ("model", "fire_os", "supported"),
    [
        ("KFTRWI", "7.3.3.1", True),
        ("KFTRWI", "7", True),
        ("KFTRWI", "8.3.1", False),
        ("KFTRWI", "70.1", False),
        ("KFTRPWI", "7.3.3.1", False),
        ("KFTRWI", "", False),
    ],
)
def test_supported_tablets(device, model, fire_os, supported):
    device = replace(device, model=model, fire_os=fire_os)
    assert (find_data(DATA, device) is not None) == supported


@pytest.mark.parametrize(
    "change",
    [
        {"id": "com.example; reboot"},
        {"category": "Games"},
        {"profiles": ["extreme"]},
        {"profiles": ["minimal"], "protected": True},
        {"id": "com.android.systemui", "profiles": ["minimal"]},
        {"protected": "yes"},
    ],
)
def test_bad_data_is_rejected(tmp_path, change):
    package = {
        "id": "com.example.app",
        "label": "Example",
        "category": "Media",
        "profiles": [],
        "protected": False,
        "note": "",
    } | change
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"model": "X", "fire_os": "7", "packages": [package]}))
    with pytest.raises(DataError):
        load_data(path)


def test_read_states(adb, tablet):
    packages = tablet["packages"] | {"com.amazon.mp3": False}
    tablet.set(packages=packages)

    states = read_states(adb, tablet.serial)

    assert states.enabled == packages
    assert states.in_use == {"com.amazon.firelauncher", "com.amazon.redstone"}


def test_incomplete_package_list_is_an_error(adb, tablet):
    tablet.set(packages={"com.amazon.mp3": True})
    with pytest.raises(AdbError, match="incomplete"):
        read_states(adb, tablet.serial)


def test_unknown_launcher_is_an_error(adb, tablet):
    tablet.set(launcher="No activity found")
    with pytest.raises(AdbError, match="launcher"):
        read_states(adb, tablet.serial)


def test_launcher_in_use_is_protected(data):
    states = PackageStates({}, frozenset({"org.example.launcher"}))
    assert "org.example.launcher" in protected_packages(data, states)
    assert protected_packages(None, states) >= ALWAYS_PROTECTED


def test_differences():
    wanted = {"a": True, "b": False, "c": True, "gone": True}
    current = {"a": False, "b": True, "c": True, "new": True}
    assert differences(wanted, current) == {"a": True, "b": False}


def test_profiles_have_nothing_that_fire_os_refuses(data):
    for name in PROFILES:
        assert not data.profile(name) & fake_adb.REFUSED
