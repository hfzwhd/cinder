import json
import zipfile

import apks
import pytest
from conftest import DATA

from cinder.core.apk import ApkError, read_apk
from cinder.core.play import (
    PLAY_IDS,
    PlayError,
    PlayFiles,
    check_apk,
    load_signers,
    signers_known,
)

SIGNERS = dict.fromkeys(PLAY_IDS, frozenset({apks.fingerprint(apks.GOOGLE)}))
GMS = "com.google.android.gms"


@pytest.mark.parametrize("utf8", [False, True])
def test_read_apk(tmp_path, utf8):
    apk = read_apk(apks.write_apk(tmp_path / "a.apk", GMS, utf8=utf8))
    assert apk.package == GMS
    assert apk.version == "9.1"
    assert apk.signers == {apks.fingerprint(apks.GOOGLE)}


@pytest.mark.parametrize(
    "schemes",
    [
        [(apks.V2, apks.ATTACKER)],
        # Android 9 trusts v3 over v2, so a genuine v2 mustn't hide a bad v3.
        [(apks.V2, apks.GOOGLE), (apks.V3, apks.ATTACKER)],
        [(apks.V3, apks.GOOGLE), (apks.V31, apks.ATTACKER)],
        [(apks.V2, apks.GOOGLE), (apks.V2, apks.ATTACKER)],
    ],
)
def test_other_signers_are_refused(tmp_path, schemes):
    path = apks.write_apk(tmp_path / "a.apk", GMS, schemes)
    with pytest.raises(PlayError, match="not signed by Google"):
        check_apk(path, SIGNERS)


def test_unsigned_is_refused(tmp_path):
    path = apks.write_apk(tmp_path / "a.apk", GMS, schemes=())
    with pytest.raises(PlayError, match="no modern Android signature"):
        check_apk(path, SIGNERS)


def test_other_apps_are_refused(tmp_path):
    path = apks.write_apk(tmp_path / "a.apk", "com.google.android.youtube")
    with pytest.raises(PlayError, match="not one of the four"):
        check_apk(path, SIGNERS)


def test_nothing_is_accepted_without_fingerprints(tmp_path):
    path = apks.write_apk(tmp_path / "a.apk", GMS)
    with pytest.raises(PlayError, match="no Google fingerprint"):
        check_apk(path, dict.fromkeys(PLAY_IDS, frozenset()))


def test_files_that_are_not_apks(tmp_path):
    text = tmp_path / "text.apk"
    text.write_text("hello")
    bundle = tmp_path / "bundle.apkm"
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.writestr("base.apk", b"")
    cut = apks.write_apk(tmp_path / "cut.apk", GMS)
    cut.write_bytes(cut.read_bytes()[:-30])
    for path in (text, bundle, cut, tmp_path / "missing.apk"):
        with pytest.raises(ApkError):
            read_apk(path)


def test_every_cut_or_flipped_byte_is_handled(tmp_path):
    data = apks.write_apk(tmp_path / "a.apk", GMS).read_bytes()
    path = tmp_path / "b.apk"
    for position in range(0, len(data), 3):
        flipped = bytes([data[position] ^ 0xFF])
        path.write_bytes(data[:position] + flipped + data[position + 1 :])
        try:
            apk = read_apk(path)
        except ApkError:
            continue
        assert len(apk.signers) == 1


def test_play_files_are_copied_then_installed_in_order(tmp_path):
    files = PlayFiles(SIGNERS)
    originals = [
        apks.write_apk(tmp_path / f"download {n}.apk", package)
        for n, package in enumerate(reversed(PLAY_IDS))
    ]
    for original in originals:
        assert not files.complete
        files.add(original)
    assert files.complete
    assert [apk.package for apk in files.in_order()] == list(PLAY_IDS)

    originals[0].write_text("swapped after the check")
    for apk in files.in_order():
        assert check_apk(apk.path, SIGNERS).package == apk.package

    folder = files.in_order()[0].path.parent
    files.close()
    assert not folder.exists()


def test_shipped_signers_file():
    path = DATA.parent / "play-signers.json"
    signers = load_signers(path)
    recorded = json.loads(path.read_text())["signers"]
    assert signers_known(signers) == all(recorded.values())
