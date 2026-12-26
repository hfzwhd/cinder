"""Package data, package states, and the rules for what may be turned off."""

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from cinder.core.adb import Adb, AdbError
from cinder.core.device import Device

PROFILES = ("minimal", "balanced", "aggressive")
CATEGORIES = ("Store", "Media", "Alexa", "Telemetry", "System")

# Android can't work, or can't be repaired over adb, without these. They are
# protected on every tablet, on top of what its data file protects.
ALWAYS_PROTECTED = frozenset(
    {
        "amazon.fireos",
        "amazon.jackson19",
        "android",
        "android.amazon.perm",
        "android.ext.services",
        "android.ext.shared",
        "com.amazon.dcp",
        "com.amazon.firelauncher",
        "com.amazon.frameworksettings",
        "com.amazon.identity.auth.device.authorization",
        "com.amazon.imp",
        "com.amazon.platform",
        "com.amazon.pm",
        "com.amazon.webview.chromium",
        "com.android.bluetooth",
        "com.android.defcontainer",
        "com.android.externalstorage",
        "com.android.inputdevices",
        "com.android.keychain",
        "com.android.packageinstaller",
        "com.android.permissioncontroller",
        "com.android.phone",
        "com.android.providers.contacts",
        "com.android.providers.downloads",
        "com.android.providers.media",
        "com.android.providers.settings",
        "com.android.server.telecom",
        "com.android.settings",
        "com.android.shell",
        "com.android.systemui",
        "com.android.webview",
    }
)

_PACKAGE_ID = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)*")


class DataError(Exception):
    """A package data file breaks the format."""


@dataclass(frozen=True)
class Package:
    id: str
    label: str
    category: str
    profiles: frozenset[str]
    protected: bool
    note: str


@dataclass(frozen=True)
class PackageData:
    model: str
    fire_os: str
    packages: Mapping[str, Package]

    def supports(self, device: Device) -> bool:
        """ "7" covers 7.3.2.9, but not 70 or 8."""
        version = device.fire_os.split(".")
        wanted = self.fire_os.split(".")
        return device.model == self.model and version[: len(wanted)] == wanted

    def profile(self, name: str) -> frozenset[str]:
        """The packages that a profile turns off."""
        if name not in PROFILES:
            raise ValueError(f"No such profile: {name}")
        return frozenset(p.id for p in self.packages.values() if name in p.profiles)


@dataclass(frozen=True)
class PackageStates:
    """Every package on the tablet, and which of them must stay on."""

    enabled: Mapping[str, bool]
    in_use: frozenset[str] = field(default_factory=frozenset)


def is_package_id(text: str) -> bool:
    return _PACKAGE_ID.fullmatch(text) is not None


def load_data(path: Path) -> PackageData:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        packages: dict[str, Package] = {}
        for item in raw["packages"]:
            package = Package(
                id=item["id"],
                label=item["label"],
                category=item["category"],
                profiles=frozenset(item["profiles"]),
                protected=item["protected"],
                note=item["note"],
            )
            _check(package, packages)
            packages[package.id] = package
        return PackageData(raw["model"], raw["fire_os"], packages)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise DataError(f"{path.name}: {error}") from error


def _check(package: Package, known: Mapping[str, Package]) -> None:
    if not is_package_id(package.id):
        raise ValueError(f"{package.id!r} is not a package")
    if package.id in known:
        raise ValueError(f"{package.id} is listed twice")
    if package.category not in CATEGORIES:
        raise ValueError(f"{package.id} has unknown category {package.category!r}")
    if unknown := package.profiles - set(PROFILES):
        raise ValueError(f"{package.id} has unknown profiles {sorted(unknown)}")
    if not isinstance(package.protected, bool):
        raise ValueError(f"{package.id}: protected must be true or false")
    if package.profiles and (package.protected or package.id in ALWAYS_PROTECTED):
        raise ValueError(f"{package.id} is protected, so no profile may list it")


def find_data(folder: Path, device: Device) -> PackageData | None:
    """The data file for this model and Fire OS version, if there is one (S5)."""
    for path in sorted(folder.glob("*.json")):
        data = load_data(path)
        if data.supports(device):
            return data
    return None


def protected_packages(
    data: PackageData | None, states: PackageStates
) -> frozenset[str]:
    """Packages that must never be turned off, whatever anyone asks for (S6)."""
    listed = (p.id for p in data.packages.values() if p.protected) if data else ()
    return ALWAYS_PROTECTED | states.in_use | frozenset(listed)


def read_states(adb: Adb, serial: str) -> PackageStates:
    listing = ("shell", "pm", "list", "packages", "--user", "0")
    everything = parse_packages(adb.read(*listing, serial=serial))
    disabled = parse_packages(adb.read(*listing, "-d", serial=serial))
    if "android" not in everything:
        raise AdbError("The tablet's package list is incomplete")
    if not disabled <= everything:
        raise AdbError("The tablet's package lists don't match")
    return PackageStates(
        enabled={package: package not in disabled for package in sorted(everything)},
        in_use=read_in_use(adb, serial),
    )


def read_in_use(adb: Adb, serial: str) -> frozenset[str]:
    """The launcher and the keyboard that are in use now."""
    launcher = adb.read(
        *("shell", "cmd", "package", "resolve-activity", "--brief"),
        *("-a", "android.intent.action.MAIN"),
        *("-c", "android.intent.category.HOME"),
        serial=serial,
    )
    keyboard = adb.read(
        *("shell", "settings", "get", "secure", "default_input_method"), serial=serial
    )
    found = parse_components(launcher) | parse_components(keyboard)
    if not parse_components(launcher):
        raise AdbError("Couldn't find out which launcher the tablet uses")
    return frozenset(found)


def parse_packages(output: str) -> set[str]:
    return {
        name
        for line in output.splitlines()
        if (name := line.strip().removeprefix("package:")) != line.strip()
        and is_package_id(name)
    }


def parse_components(output: str) -> set[str]:
    """Package names from lines such as "com.example/.Activity"."""
    return {
        package
        for line in output.splitlines()
        for package, slash, _ in [line.strip().partition("/")]
        if slash and is_package_id(package)
    }


def differences(
    wanted: Mapping[str, bool], current: Mapping[str, bool]
) -> dict[str, bool]:
    """What has to change to get to wanted. Packages that are gone are left out."""
    return {
        package: enabled
        for package, enabled in wanted.items()
        if package in current and current[package] != enabled
    }


def without_protected(
    changes: Mapping[str, bool], protected: Iterable[str]
) -> dict[str, bool]:
    blocked = set(protected)
    return {p: on for p, on in changes.items() if on or p not in blocked}
