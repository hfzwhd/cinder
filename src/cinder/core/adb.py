"""Finds the adb program that Cinder uses."""

import shutil
import subprocess
from dataclasses import dataclass

TIMEOUT_SECONDS = 10


class AdbError(Exception):
    """adb is missing, or it didn't run properly."""


@dataclass(frozen=True)
class Adb:
    path: str
    version: str


def find_adb() -> Adb:
    """Return the first adb on PATH. The AppImage puts its own adb there first."""
    path = shutil.which("adb")
    if path is None:
        raise AdbError("adb was not found")

    # "adb version" doesn't start adb's background server.
    try:
        result = subprocess.run(
            [path, "version"],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise AdbError(f"{path} did not run: {error}") from error

    return Adb(path=path, version=parse_version(result.stdout))


def parse_version(output: str) -> str:
    """Read the platform-tools version, such as "35.0.2", from "adb version"."""
    for line in output.splitlines():
        key, _, value = line.partition(" ")
        if key == "Version" and value.strip():
            return value.strip()
    raise AdbError(f"adb gave an unknown version: {output.strip()!r}")
