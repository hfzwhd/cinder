import pytest

from cinder.core.device import read_device
from cinder.core.snapshots import SnapshotError, SnapshotStore, load

PACKAGES = {"android": True, "com.amazon.mp3": False}
SETTINGS = {"private_dns_mode": None, "private_dns_specifier": None}


@pytest.fixture
def store(tmp_path):
    return SnapshotStore(tmp_path / "snapshots")


@pytest.fixture
def device(adb, tablet):
    return read_device(adb, tablet.serial)


def test_save_and_load(store, device):
    saved = store.save(device, "Balanced profile", 3, PACKAGES, SETTINGS)

    assert store.list(device.serial) == [saved] == [load(saved.path)]
    assert saved.packages == PACKAGES
    assert saved.settings == SETTINGS
    assert saved.reason == "Balanced profile"
    assert saved.change_count == 3


def test_newest_first_and_per_tablet(store, device):
    first = store.save(device, "1", 0, PACKAGES, SETTINGS)
    second = store.save(device, "2", 0, PACKAGES, SETTINGS)
    assert store.list(device.serial) == [second, first]
    assert store.list("OTHER") == []


def test_delete(store, device):
    store.delete(store.save(device, "1", 0, PACKAGES, SETTINGS))
    assert store.list(device.serial) == []


def test_save_fails_when_the_folder_cannot_be_made(tmp_path, device):
    (tmp_path / "file").touch()
    store = SnapshotStore(tmp_path / "file")
    with pytest.raises(SnapshotError, match="Couldn't save"):
        store.save(device, "1", 0, PACKAGES, SETTINGS)


@pytest.mark.parametrize(
    "damage",
    [
        lambda text: text[:40],
        lambda text: text.replace('"format": 1', '"format": 2'),
        lambda text: text.replace('"com.amazon.mp3": false', '"com.x; rm": false'),
        lambda text: text.replace('"com.amazon.mp3": false', '"com.amazon.mp3": 0'),
        lambda text: text.replace('"android": true,', ""),
        lambda text: "[]",
    ],
)
def test_damaged_snapshots_are_not_used(store, device, damage):
    path = store.save(device, "1", 0, PACKAGES, SETTINGS).path
    path.write_text(damage(path.read_text()))

    with pytest.raises(SnapshotError):
        load(path)
    assert store.list(device.serial) == []
