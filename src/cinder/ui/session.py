"""The link between the window and the core.

adb runs on one worker thread, so commands never overlap and the window never
freezes. Everything else here happens on the main thread.
"""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

from gi.repository import GLib, GObject

from cinder.core.adb import Adb, AdbError, find_adb, running_server_protocol
from cinder.core.device import Connection, Device, State, find_tablet, read_device
from cinder.core.log import CommandLog
from cinder.core.packages import (
    DataError,
    PackageData,
    PackageStates,
    find_data,
    parse_packages,
    read_states,
)
from cinder.core.runner import Batch, BatchRefused, Outcome, run_batch
from cinder.core.settings import read_settings
from cinder.core.snapshots import Snapshot, SnapshotStore

POLL_SECONDS = 2
POLLS_TO_SKIP_AFTER_ERROR = 5


@dataclass(frozen=True)
class Tablet:
    """Everything the pages show about the tablet, read in one go."""

    device: Device
    data: PackageData | None  # None if this model and version aren't supported
    states: PackageStates
    settings: dict[str, str | None]
    third_party: frozenset[str]
    snapshots: list[Snapshot]


class Session(GObject.Object):
    __gsignals__ = {  # noqa: RUF012
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, pkgdatadir: Path) -> None:
        super().__init__()
        self.pkgdatadir = pkgdatadir
        self.log = CommandLog()
        self.store = SnapshotStore()
        self.state: State | None = None  # None until the first look
        self.error = ""  # why the tablet couldn't be read
        self.tablet: Tablet | None = None
        self.batch_running = False
        self._adb: Adb | None = None
        self._connection: Connection | None = None
        self._looking = False
        self._skip_polls = 0
        self._closed = False
        self._started_server = False
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="adb")

    def start(self) -> None:
        self._look()
        GLib.timeout_add_seconds(POLL_SECONDS, self._poll)

    def refresh(self) -> None:
        """Read everything again, even if the same tablet is still connected."""
        self._connection = None
        self._look()

    def call[T](
        self,
        work: Callable[[], T],
        done: Callable[[T], None],
        failed: Callable[[Exception], None],
    ) -> None:
        """Do work on the worker thread and report back on the main thread."""
        if self._closed:
            return

        def run() -> None:
            try:
                result = work()
            except Exception as error:
                GLib.idle_add(_once, failed, error)
            else:
                GLib.idle_add(_once, done, result)

        self._worker.submit(run)

    def run(
        self,
        batch: Batch,
        on_progress: Callable[[int, int], None],
        done: Callable[[Outcome], None],
        refused: Callable[[Exception], None],
    ) -> None:
        tablet, adb = self.tablet, self._adb
        if tablet is None or adb is None or self.batch_running:
            refused(BatchRefused("The tablet isn't ready"))
            return
        self.batch_running = True

        def finish(report: Callable, value: Outcome | Exception) -> None:
            self.batch_running = False
            report(value)
            self.refresh()

        self.call(
            lambda: run_batch(
                adb,
                tablet.device,
                batch,
                self.store,
                tablet.data,
                lambda *progress: GLib.idle_add(_once, on_progress, *progress),
            ),
            lambda outcome: finish(done, outcome),
            lambda error: finish(refused, error),
        )

    def use_own_adb(self) -> None:
        """Replace the running adb server, once the user has agreed to it."""
        if self._adb:
            self.call(self._adb.restart_server, lambda _: self.refresh(), self._failed)

    def delete_snapshot(self, snapshot: Snapshot) -> None:
        self.store.delete(snapshot)
        self.refresh()

    def close(self) -> None:
        """Stop, and take along the adb server if Cinder was what started it."""
        if not self._closed and self._started_server:
            self._worker.submit(self._adb.run, ["kill-server"])
        self._closed = True
        self._worker.shutdown(wait=False)

    def _poll(self) -> bool:
        if self._closed:
            return GLib.SOURCE_REMOVE
        if self._skip_polls:
            self._skip_polls -= 1
        elif not self.batch_running:
            self._look()
        return GLib.SOURCE_CONTINUE

    def _look(self) -> None:
        if self._looking:
            return
        self._looking = True
        known = self._connection

        def work() -> tuple[Connection, Tablet | None]:
            if self._adb is None:
                self._adb = Adb(find_adb(), self.log)
                self._started_server = running_server_protocol() is None
            connection = find_tablet(self._adb)
            if known and known.state is State.NOT_FIRE:
                # adb calls it connected, but it was read already.
                connection = replace(connection, state=State.NOT_FIRE)
            if connection == known or connection.serial is None:
                return connection, None
            return self._read(self._adb, connection.serial)

        self.call(work, lambda found: self._found(known, *found), self._failed)

    def _read(self, adb: Adb, serial: str) -> tuple[Connection, Tablet | None]:
        device = read_device(adb, serial)
        if not device.is_fire_tablet:
            return Connection(State.NOT_FIRE, serial), None
        listing = ("shell", "pm", "list", "packages", "--user", "0", "-3")
        return Connection(State.CONNECTED, serial), Tablet(
            device=device,
            data=find_data(self.pkgdatadir / "packages", device),
            states=read_states(adb, serial),
            settings=read_settings(adb, serial),
            third_party=frozenset(parse_packages(adb.read(*listing, serial=serial))),
            snapshots=self.store.list(serial),
        )

    def _found(
        self, known: Connection | None, connection: Connection, tablet: Tablet | None
    ) -> None:
        self._looking = False
        if self._connection != known:  # refresh() was called in the meantime
            self._look()
            return
        if connection == known and not self.error:
            return
        self.error = ""
        self._connection = connection
        self.state = connection.state
        self.tablet = tablet
        self.emit("changed")

    def _failed(self, error: Exception) -> None:
        self._looking = False
        self._skip_polls = POLLS_TO_SKIP_AFTER_ERROR
        self._connection = None
        message = str(error) or type(error).__name__
        if not isinstance(error, AdbError | DataError):
            message = f"{type(error).__name__}: {message}"
        if message != self.error:
            self.error = message
            self.tablet = None
            self.emit("changed")


def _once(function: Callable, *args: object) -> bool:
    function(*args)
    return GLib.SOURCE_REMOVE
