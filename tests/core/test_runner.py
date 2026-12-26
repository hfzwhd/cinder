from dataclasses import replace
from types import SimpleNamespace

import pytest
from conftest import DATA

from cinder.core import play, runner
from cinder.core.apk import Apk
from cinder.core.device import read_device
from cinder.core.packages import differences, load_data, read_states
from cinder.core.runner import (
    Batch,
    BatchRefused,
    install_steps,
    package_steps,
    restore_batch,
    run_batch,
    settings_steps,
    uninstall_steps,
)
from cinder.core.settings import dns_settings, read_settings
from cinder.core.snapshots import SnapshotStore


class Setup:
    def __init__(self, adb, tablet, folder):
        self.adb = adb
        self.tablet = tablet
        self.device = read_device(adb, tablet.serial)
        self.data = load_data(DATA / "KFTRWI-7.json")
        self.store = SnapshotStore(folder)

    def run(self, batch, **changes):
        kwargs = {"device": self.device, "data": self.data} | changes
        return run_batch(self.adb, batch=batch, store=self.store, **kwargs)

    def profile(self, name):
        states = read_states(self.adb, self.tablet.serial).enabled
        wanted = dict.fromkeys(sorted(self.data.profile(name)), False)
        return Batch(name, package_steps(differences(wanted, states)), profile=name)

    def restore(self, snapshot):
        return restore_batch(
            snapshot,
            read_states(self.adb, self.tablet.serial),
            read_settings(self.adb, self.tablet.serial),
            self.data,
        )


@pytest.fixture
def setup(adb, tablet, tmp_path):
    return Setup(adb, tablet, tmp_path / "snapshots")


@pytest.mark.parametrize("name", ["minimal", "balanced", "aggressive"])
def test_profile_then_restore_puts_everything_back(setup, tablet, name):
    # One package was already off, and has to be off again afterwards.
    tablet.set(packages=tablet["packages"] | {"com.amazon.weather": False})
    before = tablet["packages"]

    outcome = setup.run(setup.profile(name))
    assert outcome.succeeded
    assert tablet.disabled == setup.data.profile(name) | {"com.amazon.weather"}

    assert setup.run(setup.restore(outcome.snapshot)).succeeded
    assert tablet["packages"] == before


def test_runs_exactly_the_previewed_commands_after_the_snapshot(setup, tablet):
    batch = setup.profile("minimal")
    outcome = setup.run(batch)

    assert [["adb", *c] for c in tablet.changes] == [
        step.command.split() for step in batch.steps
    ]
    assert batch.steps[0].command.startswith("adb shell pm disable-user --user 0 com.")
    assert all(outcome.snapshot.packages.values())  # saved before the changes


def test_waits_until_the_tablet_has_saved(setup, monkeypatch):
    waits = []
    monkeypatch.setattr(runner, "SAVE_SECONDS", 15)
    clock = SimpleNamespace(sleep=waits.append)
    monkeypatch.setattr(runner, "time", clock)

    assert setup.run(setup.profile("minimal")).succeeded
    assert waits == [15]


def test_waits_for_the_changes_before_a_failure_too(setup, tablet, monkeypatch):
    waits = []
    monkeypatch.setattr(runner, "SAVE_SECONDS", 15)
    monkeypatch.setattr(runner, "time", SimpleNamespace(sleep=waits.append))
    batch = setup.profile("minimal")
    tablet.set(fail_on=batch.steps[2].package)

    assert setup.run(batch).done == 2
    assert waits == [15]


def test_never_uninstalls_packages(setup, tablet):
    setup.run(setup.profile("aggressive"))
    assert not any("uninstall" in command for command in tablet["commands"])


def test_failed_snapshot_blocks_the_batch(setup, tablet, tmp_path):
    (tmp_path / "file").touch()
    setup.store = SnapshotStore(tmp_path / "file")
    with pytest.raises(BatchRefused, match="Nothing was changed"):
        setup.run(setup.profile("minimal"))
    assert tablet.changes == []


@pytest.mark.parametrize(
    "package",
    [
        "com.android.systemui",
        "com.amazon.dcp",  # protected by the data file
        "com.amazon.redstone",  # the keyboard
        "org.example.launcher",  # the launcher in use
    ],
)
def test_protected_packages_are_refused(setup, tablet, package):
    tablet.set(
        packages=tablet["packages"] | {"org.example.launcher": True},
        launcher="org.example.launcher/.Home",
    )
    batch = Batch("Test", package_steps({"com.amazon.mp3": False, package: False}))
    with pytest.raises(BatchRefused, match="protected"):
        setup.run(batch)
    assert tablet.changes == []


def test_profile_needs_a_supported_tablet(setup, tablet):
    batch = setup.profile("minimal")
    with pytest.raises(BatchRefused, match="no profile"):
        setup.run(batch, data=None)
    with pytest.raises(BatchRefused, match="no profile"):
        setup.run(batch, device=replace(setup.device, fire_os="8.3"))
    assert tablet.changes == []


def test_unsupported_tablet_can_toggle_and_restore(setup, tablet):
    batch = Batch("1 app", package_steps({"com.amazon.mp3": False}))
    outcome = setup.run(batch, data=None)
    assert tablet.disabled == {"com.amazon.mp3"}

    setup.data = None
    assert setup.run(setup.restore(outcome.snapshot)).succeeded
    assert tablet.disabled == set()


def test_stops_at_the_first_failure(setup, tablet):
    batch = setup.profile("minimal")
    tablet.set(fail_on=batch.steps[2].package)

    outcome = setup.run(batch)

    assert not outcome.succeeded
    assert outcome.done == 2
    assert outcome.failed == batch.steps[2]
    assert "SecurityException" in outcome.problem
    assert len(tablet.changes) == 3
    assert "Stopped" in setup.adb.log.text()

    tablet.set(fail_on=None)
    assert setup.run(setup.restore(outcome.snapshot)).succeeded
    assert tablet.disabled == set()


def test_change_that_does_not_stick_is_reported(setup, tablet):
    tablet.set(ignore="com.amazon.mp3")
    outcome = setup.run(Batch("Test", package_steps({"com.amazon.mp3": False})))
    assert not outcome.succeeded
    assert "com.amazon.mp3" in outcome.problem


def test_unplugged_tablet_changes_nothing(setup, tablet):
    batch = setup.profile("minimal")
    tablet.set(devices="")
    with pytest.raises(BatchRefused, match="Nothing was changed"):
        setup.run(batch)


def test_restore_does_not_turn_off_a_protected_package(setup, tablet):
    everything = tablet["packages"]
    tablet.set(packages=everything | {"com.android.keychain": False})
    snapshot = setup.run(setup.profile("minimal")).snapshot
    tablet.set(packages=everything)

    batch = setup.restore(snapshot)

    assert batch.skipped == ("com.android.keychain",)
    assert setup.run(batch).succeeded
    assert tablet.disabled == set()


def test_private_dns_and_restore(setup, tablet):
    changes = dns_settings("hostname", "dns.example.com")
    outcome = setup.run(Batch("Private DNS", settings_steps(changes)))
    assert outcome.succeeded
    assert tablet["settings"] == {
        "private_dns_specifier": "dns.example.com",
        "private_dns_mode": "hostname",
    }

    assert setup.run(setup.restore(outcome.snapshot)).succeeded
    assert tablet["settings"] == {}


def test_play_install_and_removal(setup, tablet, tmp_path):
    apks = [Apk(tmp_path / f"{p}.apk", p, "1", frozenset()) for p in play.PLAY_IDS]
    before = tablet["packages"]

    assert setup.run(Batch("Install", install_steps(apks))).succeeded
    assert [c[1].rsplit("/")[-1] for c in tablet.changes] == [
        "com.google.android.gsf.login.apk",
        "com.google.android.gsf.apk",
        "com.google.android.gms.apk",
        "com.android.vending.apk",
    ]

    steps = uninstall_steps([*play.PLAY_IDS, "com.amazon.mp3"])
    assert [s.package for s in steps] == list(reversed(play.PLAY_IDS))
    assert setup.run(Batch("Remove", steps)).succeeded
    assert tablet["packages"] == before


def test_only_removes_play_apps_that_were_added(setup, tablet):
    # Here Google Play came with the tablet, so it isn't Cinder's to remove.
    tablet.set(packages=tablet["packages"] | {"com.android.vending": True})
    with pytest.raises(BatchRefused, match="only removes"):
        setup.run(Batch("Remove", uninstall_steps(["com.android.vending"])))
    assert tablet.changes == []


def test_steps_reject_anything_a_shell_could_misread():
    with pytest.raises(ValueError, match="not a package"):
        package_steps({"com.amazon.mp3; reboot": False})
    with pytest.raises(ValueError, match="doesn't set"):
        settings_steps({"private_dns_specifier": "a.b; reboot"})
    with pytest.raises(ValueError, match="doesn't set"):
        settings_steps({"adb_enabled": "0"})
