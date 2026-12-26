"""Finds the tablet and reads what it is."""

import re
from dataclasses import dataclass
from enum import Enum, auto

from cinder.core.adb import Adb, AdbError, running_server_protocol


class State(Enum):
    NO_DEVICE = auto()
    UNAUTHORISED = auto()
    OTHER_ADB = auto()
    NO_PERMISSION = auto()
    OFFLINE = auto()
    SEVERAL = auto()
    NOT_FIRE = auto()
    CONNECTED = auto()


@dataclass(frozen=True)
class Connection:
    state: State
    serial: str | None = None


@dataclass(frozen=True)
class Device:
    serial: str
    manufacturer: str
    model: str
    fire_os: str
    android_sdk: int
    abis: tuple[str, ...]
    battery_percent: int | None
    storage_total: int | None  # bytes
    storage_free: int | None  # bytes

    @property
    def is_fire_tablet(self) -> bool:
        return self.manufacturer == "Amazon" and self.model.startswith("KF")


def find_tablet(adb: Adb) -> Connection:
    """See what is plugged in. Never replaces an adb server that is running."""
    running = running_server_protocol()
    if running is not None and running != adb.program.protocol:
        return Connection(State.OTHER_ADB)
    result = adb.run(["devices"], poll=True)
    if result.returncode != 0:
        raise AdbError(result.output.strip() or "adb devices failed")
    return parse_devices(result.output)


def parse_devices(output: str) -> Connection:
    lines = output.partition("List of devices attached")[2].strip().splitlines()
    # Emulators and tablets on the network are left alone.
    rows = [
        (serial, state)
        for serial, _, state in (line.partition("\t") for line in lines)
        if state and not serial.startswith("emulator-") and ":" not in serial
    ]
    if not rows:
        return Connection(State.NO_DEVICE)
    if len(rows) > 1:
        return Connection(State.SEVERAL)
    serial, state = rows[0]
    if state == "device":
        return Connection(State.CONNECTED, serial)
    if state in ("unauthorized", "authorizing"):
        return Connection(State.UNAUTHORISED)
    if state.startswith("no permissions"):
        return Connection(State.NO_PERMISSION)
    return Connection(State.OFFLINE)


def read_device(adb: Adb, serial: str) -> Device:
    props = parse_props(adb.read("shell", "getprop", serial=serial))
    sdk = props.get("ro.build.version.sdk", "")
    total, free = parse_storage(adb.read("shell", "df", "-k", "/data", serial=serial))
    return Device(
        serial=serial,
        manufacturer=props.get("ro.product.manufacturer", ""),
        model=props.get("ro.product.model", ""),
        fire_os=parse_fire_os(props),
        android_sdk=int(sdk) if sdk.isdecimal() else 0,
        abis=tuple(filter(None, props.get("ro.product.cpu.abilist", "").split(","))),
        battery_percent=parse_battery(
            adb.read("shell", "dumpsys", "battery", serial=serial)
        ),
        storage_total=total,
        storage_free=free,
    )


def parse_props(output: str) -> dict[str, str]:
    return dict(re.findall(r"^\[(.+?)\]: \[(.*)\]\r?$", output, re.M))


def parse_fire_os(props: dict[str, str]) -> str:
    """The Fire OS version, such as "7.3.3.1", or "" if this isn't Fire OS."""
    # ro.build.version.fireos comes last because it only says "7.0" on 7.3.3.1.
    names = ("ro.build.version.name", "ro.build.mktg.fireos", "ro.build.version.fireos")
    for name in names:
        if version := re.search(r"\d+(\.\d+)+", props.get(name, "")):
            return version[0]
    return ""


def parse_battery(output: str) -> int | None:
    level = re.search(r"^\s*level: (\d+)", output, re.M)
    return int(level[1]) if level else None


def parse_storage(output: str) -> tuple[int | None, int | None]:
    """Total and free bytes from "df -k", whose first row is a heading."""
    lines = output.strip().splitlines()
    fields = lines[-1].split() if lines else []
    if len(fields) < 6 or not (fields[1].isdecimal() and fields[3].isdecimal()):
        return None, None
    return int(fields[1]) * 1024, int(fields[3]) * 1024
