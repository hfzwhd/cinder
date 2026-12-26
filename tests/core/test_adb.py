import socket
import threading

import pytest

from cinder.core.adb import (
    AdbError,
    find_adb,
    parse_version,
    running_server_protocol,
)

VERSION_OUTPUT = """\
Android Debug Bridge version 1.0.41
Version 35.0.2-android-tools
Installed as /usr/bin/adb
Running on Linux 7.0.0 (x86_64)
"""


@pytest.fixture
def script(tmp_path, monkeypatch):
    """Put a script named adb on PATH and leave nothing else there."""

    def install(text):
        path = tmp_path / "adb"
        path.write_text(f"#!/bin/sh\n{text}\n")
        path.chmod(0o755)
        return str(path)

    monkeypatch.setenv("PATH", str(tmp_path))
    return install


def test_find_adb(script):
    # Only answers "version", so any other command would fail the test.
    path = script(f"""[ "$*" = version ] || exit 1\necho '{VERSION_OUTPUT}'""")

    program = find_adb()

    assert program.path == path
    assert program.version == "35.0.2-android-tools"
    assert program.protocol == 41


@pytest.mark.usefixtures("script")
def test_missing_adb():
    with pytest.raises(AdbError, match="not found"):
        find_adb()


def test_adb_that_fails(script):
    script("exit 1")
    with pytest.raises(AdbError, match="did not run"):
        find_adb()


@pytest.mark.parametrize(
    "output", ["", "Android Debug Bridge version 1.0.41\n", "Version 35.0.2\n"]
)
def test_unknown_version_output(output):
    with pytest.raises(AdbError, match="unknown version"):
        parse_version(output)


def serve_once(monkeypatch, reply):
    server = socket.create_server(("127.0.0.1", 0))
    monkeypatch.setenv("ANDROID_ADB_SERVER_PORT", str(server.getsockname()[1]))

    def answer():
        connection, _ = server.accept()
        with connection, server:
            assert connection.recv(100) == b"000Chost:version"
            connection.sendall(reply)

    threading.Thread(target=answer, daemon=True).start()


def test_running_server(monkeypatch):
    serve_once(monkeypatch, b"OKAY00040029")
    assert running_server_protocol() == 0x29 == 41


def test_something_else_on_the_port(monkeypatch):
    serve_once(monkeypatch, b"HTTP/1.1 400")
    with pytest.raises(AdbError, match="not an adb server"):
        running_server_protocol()


def test_no_server(monkeypatch):
    monkeypatch.setenv("ANDROID_ADB_SERVER_PORT", "1")
    assert running_server_protocol() is None


def test_log_has_commands_and_results(adb, tablet):
    adb.run(["shell", "getprop"], serial=tablet.serial)

    text = adb.log.path.read_text()
    assert "$ adb shell getprop" in text
    assert "[ro.product.model]: [KFTRWI]" in text
    assert text == adb.log.text()


def test_unchanged_polls_are_logged_once(adb, tablet):
    for _ in range(3):
        adb.run(["devices"], poll=True)
    assert adb.log.text().count("$ adb devices") == 1

    tablet.set(devices="")
    adb.run(["devices"], poll=True)
    assert adb.log.text().count("$ adb devices") == 2


def test_slow_command(adb, tablet, tmp_path):
    (tmp_path / "bin" / "adb").write_text("#!/bin/sh\nexec sleep 5\n")
    with pytest.raises(AdbError, match="too long"):
        adb.run(["devices"], timeout=0.2)
    assert "No answer" in adb.log.text()
