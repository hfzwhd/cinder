"""Changes the tablet: plans a batch of commands, then runs exactly those.

Every change goes through run_batch, so none can skip the safety rules.
"""

import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from cinder.core.adb import Adb, AdbError, command_line
from cinder.core.apk import Apk
from cinder.core.device import Device
from cinder.core.packages import (
    PackageData,
    PackageStates,
    differences,
    is_package_id,
    parse_packages,
    protected_packages,
    read_states,
    without_protected,
)
from cinder.core.play import PLAY_IDS
from cinder.core.settings import MANAGED, read_settings, settings_differences
from cinder.core.snapshots import Snapshot, SnapshotError, SnapshotStore

INSTALL_TIMEOUT_SECONDS = 600

# Android keeps package changes in memory and only saves them about 10 seconds
# later. A restart before that can lose them.
SAVE_SECONDS = 15


class BatchRefused(Exception):
    """The batch didn't start, so the tablet hasn't changed."""


@dataclass(frozen=True)
class Step:
    args: tuple[str, ...]
    success: str  # a regular expression that the command's output must match
    package: str | None = None
    enable: bool | None = None  # for a step that turns a package on or off
    setting: tuple[str, str | None] | None = None
    uninstall: bool = False
    timeout: float = 60

    @property
    def command(self) -> str:
        return command_line(self.args)


@dataclass(frozen=True)
class Batch:
    title: str  # such as "Balanced profile"
    steps: tuple[Step, ...]
    profile: str | None = None
    skipped: tuple[str, ...] = ()  # protected packages a restore leaves alone


@dataclass(frozen=True)
class Outcome:
    snapshot: Snapshot
    done: int
    failed: Step | None = None
    problem: str = ""

    @property
    def succeeded(self) -> bool:
        return not self.problem


def package_steps(changes: Mapping[str, bool]) -> tuple[Step, ...]:
    steps = []
    for package, enable in changes.items():
        if not is_package_id(package):
            raise ValueError(f"{package!r} is not a package")
        verb, state = (
            ("enable", "enabled") if enable else ("disable-user", "disabled-user")
        )
        steps.append(
            Step(
                ("shell", "pm", verb, "--user", "0", package),
                rf"Package {re.escape(package)} new state: {state}\b",
                package=package,
                enable=enable,
            )
        )
    return tuple(steps)


def settings_steps(changes: Mapping[str, str | None]) -> tuple[Step, ...]:
    steps = []
    for name, value in changes.items():
        if name not in MANAGED or not re.fullmatch(r"[A-Za-z0-9.-]+", value or "x"):
            raise ValueError(f"Cinder doesn't set {name} to {value!r}")
        if value is None:
            args = ("shell", "settings", "delete", "global", name)
            success = r"Deleted \d+ rows"
        else:
            args = ("shell", "settings", "put", "global", name, value)
            success = r"\A\s*\Z"  # it only prints something when it fails
        steps.append(Step(args, success, setting=(name, value)))
    return tuple(steps)


def install_steps(apks: Sequence[Apk]) -> tuple[Step, ...]:
    return tuple(
        Step(
            ("install", str(apk.path)),
            r"^Success\b",
            package=apk.package,
            timeout=INSTALL_TIMEOUT_SECONDS,
        )
        for apk in apks
    )


def uninstall_steps(packages: Sequence[str]) -> tuple[Step, ...]:
    """Remove Google Play, in the opposite order to installing it."""
    wanted = [package for package in PLAY_IDS if package in packages]
    return tuple(
        Step(("uninstall", package), r"^Success\b", package=package, uninstall=True)
        for package in reversed(wanted)
    )


def restore_batch(
    snapshot: Snapshot,
    states: PackageStates,
    settings: Mapping[str, str | None],
    data: PackageData | None,
) -> Batch:
    changes = differences(snapshot.packages, states.enabled)
    allowed = without_protected(changes, protected_packages(data, states))
    return Batch(
        title="Restore",
        steps=package_steps(allowed)
        + settings_steps(settings_differences(snapshot.settings, settings)),
        skipped=tuple(package for package in changes if package not in allowed),
    )


def run_batch(
    adb: Adb,
    device: Device,
    batch: Batch,
    store: SnapshotStore,
    data: PackageData | None,
    on_progress: Callable[[int, int], None] = lambda done, total: None,
) -> Outcome:
    """Snapshot the tablet, run the commands in order, and stop at a failure."""
    adb.log.note(f"{batch.title}: {len(batch.steps)} commands")
    if batch.profile and (data is None or not data.supports(device)):
        raise BatchRefused("There is no profile for this tablet and Fire OS version")
    try:
        states = read_states(adb, device.serial)
        settings = read_settings(adb, device.serial)
        _check_steps(adb, device, batch, data, states)
        snapshot = store.save(
            device, batch.title, len(batch.steps), states.enabled, settings
        )
    except (AdbError, SnapshotError) as error:
        raise BatchRefused(f"Nothing was changed. {error}") from error
    adb.log.note(f"Snapshot saved: {snapshot.path}")

    for done, step in enumerate(batch.steps):
        on_progress(done, len(batch.steps))
        problem = _run_step(adb, device, step)
        if problem:
            adb.log.note(f"Stopped: {problem}")
            _wait_for_save(batch.steps[:done])
            return Outcome(snapshot, done, step, problem)
    on_progress(len(batch.steps), len(batch.steps))
    _wait_for_save(batch.steps)

    problem = _verify(adb, device, batch)
    adb.log.note(problem or f"{batch.title}: finished")
    return Outcome(snapshot, len(batch.steps), problem=problem)


def _wait_for_save(steps: Sequence[Step]) -> None:
    if any(step.enable is not None for step in steps):
        time.sleep(SAVE_SECONDS)


def _check_steps(
    adb: Adb,
    device: Device,
    batch: Batch,
    data: PackageData | None,
    states: PackageStates,
) -> None:
    """Check against the tablet as it is now, not as it was at the preview."""
    protected = protected_packages(data, states)
    for step in batch.steps:
        if step.enable is False and step.package in protected:
            raise BatchRefused(f"{step.package} is protected. Nothing was changed.")
    removed = {step.package for step in batch.steps if step.uninstall}
    if removed:
        listing = adb.read(
            *("shell", "pm", "list", "packages", "--user", "0", "-3"),
            serial=device.serial,
        )
        if not removed <= parse_packages(listing) & set(PLAY_IDS):
            raise BatchRefused("Cinder only removes the Google Play apps it added.")


def _run_step(adb: Adb, device: Device, step: Step) -> str:
    """Run one step. Returns what went wrong, or "" if nothing did."""
    try:
        result = adb.run(step.args, serial=device.serial, timeout=step.timeout)
    except AdbError as error:
        return str(error)
    # pm can report a failure and still exit with 0, so its words count too.
    if result.returncode != 0 or not re.search(step.success, result.output, re.M):
        return result.output.strip() or f"{step.command} failed"
    return ""


def _verify(adb: Adb, device: Device, batch: Batch) -> str:
    """Read the tablet again. Returns what isn't as the batch should have left it."""
    try:
        states = read_states(adb, device.serial).enabled
        settings = read_settings(adb, device.serial)
    except AdbError as error:
        return f"The commands ran, but checking the result failed: {error}"
    wrong = []
    for step in batch.steps:
        if step.setting:
            name, value = step.setting
            if settings[name] != value:
                wrong.append(name)
        elif step.enable is not None:
            if states.get(step.package) != step.enable:
                wrong.append(step.package)
        elif (step.package in states) == step.uninstall:
            wrong.append(step.package)
    if wrong:
        return f"The tablet didn't keep these changes: {', '.join(wrong)}"
    return ""
