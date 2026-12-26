"""Saves what a tablet looked like before a change, so it can be put back."""

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cinder.core.device import Device
from cinder.core.packages import is_package_id

FORMAT = 1


class SnapshotError(Exception):
    """A snapshot couldn't be saved or read."""


@dataclass(frozen=True)
class Snapshot:
    created: datetime
    serial: str
    model: str
    fire_os: str
    reason: str  # what Cinder was about to do, such as "Balanced profile"
    change_count: int
    packages: Mapping[str, bool]  # package to enabled
    settings: Mapping[str, str | None]  # Android global settings, None if not set
    path: Path | None = None


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "cinder" / "snapshots"


class SnapshotStore:
    """One folder of JSON files for each tablet."""

    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder or data_dir()

    def _device_folder(self, serial: str) -> Path:
        name = re.sub(r"[^A-Za-z0-9_-]", "_", serial)
        return self.folder / name

    def save(
        self,
        device: Device,
        reason: str,
        change_count: int,
        packages: Mapping[str, bool],
        settings: Mapping[str, str | None],
    ) -> Snapshot:
        """Write a snapshot, then read it back to be sure that it can be used."""
        created = datetime.now(UTC)
        folder = self._device_folder(device.serial)
        path = folder / f"{created:%Y%m%dT%H%M%S%f}.json"
        content = {
            "format": FORMAT,
            "created": created.isoformat(),
            "serial": device.serial,
            "model": device.model,
            "fire_os": device.fire_os,
            "reason": reason,
            "change_count": change_count,
            "packages": dict(packages),
            "settings": dict(settings),
        }
        temporary = path.with_suffix(".tmp")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with temporary.open("w", encoding="utf-8") as file:
                json.dump(content, file, indent=1)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(path)
        except OSError as error:
            raise SnapshotError(f"Couldn't save the snapshot: {error}") from error
        saved = load(path)
        if saved.packages != packages or saved.settings != settings:
            raise SnapshotError("The snapshot didn't save properly")
        return saved

    def list(self, serial: str) -> list[Snapshot]:
        """A tablet's snapshots, newest first. Damaged files are left out."""
        snapshots = []
        for path in self._device_folder(serial).glob("*.json"):
            try:
                snapshots.append(load(path))
            except SnapshotError:
                continue
        return sorted(snapshots, key=lambda s: s.created, reverse=True)

    def delete(self, snapshot: Snapshot) -> None:
        if snapshot.path:
            snapshot.path.unlink(missing_ok=True)


def load(path: Path) -> Snapshot:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw["format"] != FORMAT:
            raise ValueError(f"unknown format {raw['format']!r}")
        packages = raw["packages"]
        settings = raw["settings"]
        if "android" not in packages:
            raise ValueError("the package list is incomplete")
        for package, enabled in packages.items():
            if not is_package_id(package) or not isinstance(enabled, bool):
                raise ValueError(f"bad entry for {package!r}")
        return Snapshot(
            created=datetime.fromisoformat(raw["created"]),
            serial=raw["serial"],
            model=raw["model"],
            fire_os=raw["fire_os"],
            reason=raw["reason"],
            change_count=raw["change_count"],
            packages=packages,
            settings=settings,
            path=path,
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise SnapshotError(f"Couldn't read {path.name}: {error}") from error
