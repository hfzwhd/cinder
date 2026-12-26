import pytest

from cinder.core.adb import AdbError, find_adb, parse_version

VERSION_OUTPUT = """\
Android Debug Bridge version 1.0.41
Version 35.0.2-android-tools
Installed as /usr/bin/adb
Running on Linux 7.0.0 (x86_64)
"""


@pytest.fixture
def fake_adb(tmp_path, monkeypatch):
    """Put a script named adb on PATH and leave nothing else there."""

    def install(script):
        path = tmp_path / "adb"
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o755)
        return str(path)

    monkeypatch.setenv("PATH", str(tmp_path))
    return install


def test_find_adb_returns_path_and_version(fake_adb):
    # Only answers "version", so any other command would fail the test.
    path = fake_adb(f"""[ "$*" = version ] || exit 1\necho '{VERSION_OUTPUT}'""")

    adb = find_adb()

    assert adb.path == path
    assert adb.version == "35.0.2-android-tools"


@pytest.mark.usefixtures("fake_adb")
def test_missing_adb():
    with pytest.raises(AdbError, match="not found"):
        find_adb()


def test_adb_that_fails(fake_adb):
    fake_adb("exit 1")

    with pytest.raises(AdbError, match="did not run"):
        find_adb()


@pytest.mark.parametrize(
    "output", ["", "Android Debug Bridge version 1.0.41\n", "Version \n"]
)
def test_unknown_version_output(output):
    with pytest.raises(AdbError, match="unknown version"):
        parse_version(output)
