"""The Android settings that Cinder changes: private DNS."""

import re
from collections.abc import Mapping

from cinder.core.adb import Adb

DNS_MODE = "private_dns_mode"
DNS_HOST = "private_dns_specifier"
MANAGED = (DNS_HOST, DNS_MODE)  # the host is set first, so the mode never lacks one

DNS_MIN_SDK = 28

_LABEL = r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)"
_HOSTNAME = re.compile(rf"(?=.{{4,253}}$){_LABEL}(\.{_LABEL})+")


def is_hostname(text: str) -> bool:
    """Private DNS needs a host name. Android doesn't take an address like 1.1.1.1."""
    return bool(_HOSTNAME.fullmatch(text)) and not text.replace(".", "").isdecimal()


def read_settings(adb: Adb, serial: str) -> dict[str, str | None]:
    """The managed settings. None means that a setting was never set."""
    values: dict[str, str | None] = {}
    for name in MANAGED:
        value = adb.read("shell", "settings", "get", "global", name, serial=serial)
        value = value.strip()
        values[name] = None if value in ("", "null") else value
    return values


def dns_settings(mode: str, host: str = "") -> dict[str, str | None]:
    """What to set for "opportunistic" (automatic), "off", or "hostname"."""
    if mode in ("opportunistic", "off"):
        return {DNS_MODE: mode}
    if mode != "hostname" or not is_hostname(host):
        raise ValueError(f"{host!r} is not a host name")
    return {DNS_HOST: host, DNS_MODE: mode}


def settings_differences(
    wanted: Mapping[str, str | None], current: Mapping[str, str | None]
) -> dict[str, str | None]:
    return {
        name: wanted[name]
        for name in MANAGED
        if name in wanted and wanted[name] != current.get(name)
    }
