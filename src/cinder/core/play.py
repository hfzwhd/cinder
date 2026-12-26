"""Google Play: the four files it needs, their order, and who must sign them."""

import json
import re
import shutil
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from cinder.core.apk import Apk, ApkError, read_apk

_APKMIRROR = "https://www.apkmirror.com/apk/google-inc"


@dataclass(frozen=True)
class PlayPackage:
    id: str
    label: str
    advice: str
    page: str


# In the order that they have to be installed. APKMirror puts a bot check in front
# of its files, so each page is the closest that Cinder can link to. These work on
# Android 9 with arm64, and Google Play updates itself later.
PLAY_PACKAGES = (
    PlayPackage(
        "com.google.android.gsf.login",
        "Google Account Manager",
        "Version 7.1.2",
        f"{_APKMIRROR}/google-account-manager/google-account-manager-7-1-2-release/"
        "google-account-manager-7-1-2-android-apk-download/",
    ),
    PlayPackage(
        "com.google.android.gsf",
        "Google Services Framework",
        "Version 9-4832352",
        f"{_APKMIRROR}/google-services-framework/"
        "google-services-framework-9-4832352-release/"
        "google-services-framework-9-4832352-android-apk-download/",
    ),
    PlayPackage(
        "com.google.android.gms",
        "Google Play services",
        "Version 26.49.65 (100400)",
        f"{_APKMIRROR}/google-play-services/google-play-services-26-49-65-release/"
        "google-play-services-26-49-65-100400-1044527986-android-apk-download/",
    ),
    PlayPackage(
        "com.android.vending",
        "Google Play Store",
        "Version 55.1.15",
        f"{_APKMIRROR}/google-play-store/google-play-store-55-1-15-release/"
        "google-play-store-55-1-15-24-0-pr-1047245551-5-android-apk-download/",
    ),
)
PLAY_IDS = tuple(package.id for package in PLAY_PACKAGES)


class PlayError(Exception):
    """A file isn't one that Cinder will install."""


def load_signers(path: Path) -> dict[str, frozenset[str]]:
    """The certificate fingerprints that each package may be signed with."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    signers = {}
    for package in PLAY_IDS:
        prints = frozenset(raw["signers"][package])
        if not all(re.fullmatch(r"[0-9a-f]{64}", item) for item in prints):
            raise ValueError(f"{package} has a bad fingerprint")
        signers[package] = prints
    return signers


def signers_known(signers: Mapping[str, frozenset[str]]) -> bool:
    return all(signers.get(package) for package in PLAY_IDS)


def check_apk(path: Path, signers: Mapping[str, frozenset[str]]) -> Apk:
    """Return the APK if it is one of the four and Google signed it (S9)."""
    try:
        apk = read_apk(path)
    except ApkError as error:
        raise PlayError(str(error)) from error
    if apk.package not in PLAY_IDS:
        raise PlayError(f"{path.name} is not one of the four files")
    expected = signers.get(apk.package)
    if not expected:
        raise PlayError(f"Cinder has no Google fingerprint for {apk.package} yet")
    if not apk.signers or not apk.signers <= expected:
        raise PlayError(f"{path.name} is not signed by Google. Don't install it")
    return apk


class PlayFiles:
    """Private copies of the checked files.

    The copy is what gets checked and installed, so changing the original after
    the check makes no difference.
    """

    def __init__(self, signers: Mapping[str, frozenset[str]]) -> None:
        self._signers = signers
        self._folder = tempfile.TemporaryDirectory(prefix="cinder-play-")
        self.apks: dict[str, Apk] = {}

    def add(self, original: Path) -> Apk:
        folder = Path(tempfile.mkdtemp(dir=self._folder.name))
        try:
            copy = Path(shutil.copyfile(original, folder / "file.apk"))
            check = copy.rename(folder / original.name)
            apk = check_apk(check, self._signers)
            final = check.rename(folder / f"{apk.package}.apk")
        except OSError as error:
            shutil.rmtree(folder, ignore_errors=True)
            raise PlayError(f"Couldn't read {original.name}: {error}") from error
        except PlayError:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        apk = Apk(final, apk.package, apk.version, apk.signers)
        self.apks[apk.package] = apk
        return apk

    @property
    def complete(self) -> bool:
        return all(package in self.apks for package in PLAY_IDS)

    def in_order(self) -> list[Apk]:
        return [self.apks[package] for package in PLAY_IDS]

    def close(self) -> None:
        self._folder.cleanup()


def installed_play(packages: Iterable[str]) -> list[str]:
    present = set(packages)
    return [package for package in PLAY_IDS if package in present]
