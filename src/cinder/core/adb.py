"""Runs adb. Nothing else in Cinder starts it."""

import os
import re
import shlex
import shutil
import socket
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass

from cinder.core.log import CommandLog

TIMEOUT_SECONDS = 30


class AdbError(Exception):
    """adb is missing, or a command failed."""


@dataclass(frozen=True)
class AdbProgram:
    path: str
    version: str
    protocol: int  # adb restarts a running server whose number is different


@dataclass(frozen=True)
class Result:
    output: str
    returncode: int


def find_adb() -> AdbProgram:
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

    version, protocol = parse_version(result.stdout)
    return AdbProgram(path, version, protocol)


def parse_version(output: str) -> tuple[str, int]:
    """Read the version, such as "35.0.2", and the protocol, such as 41."""
    protocol = re.search(r"^Android Debug Bridge version 1\.0\.(\d+)$", output, re.M)
    version = re.search(r"^Version (\S+)$", output, re.M)
    if not protocol or not version:
        raise AdbError(f"adb gave an unknown version: {output.strip()!r}")
    return version[1], int(protocol[1])


def running_server_protocol() -> int | None:
    """Ask the running adb server for its protocol, without starting one."""
    port = int(os.environ.get("ANDROID_ADB_SERVER_PORT", "5037"))
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2) as connection:
            connection.sendall(b"000Chost:version")
            reply = b""
            while len(reply) < 12 and (part := connection.recv(12 - len(reply))):
                reply += part
    except OSError:
        return None
    if not re.fullmatch(rb"OKAY0004[0-9a-fA-F]{4}", reply):
        raise AdbError(f"The program on port {port} is not an adb server")
    return int(reply[8:], 16)


class Adb:
    """Runs adb commands and writes each one to the log."""

    def __init__(self, program: AdbProgram, log: CommandLog) -> None:
        self.program = program
        self.log = log

    def run(
        self,
        args: Sequence[str],
        *,
        serial: str | None = None,
        timeout: float = TIMEOUT_SECONDS,
        poll: bool = False,
    ) -> Result:
        line = command_line(args)
        argv = [self.program.path]
        if serial:
            argv += ["-s", serial]
        try:
            done = subprocess.run(
                [*argv, *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as error:
            self.log.command(line, f"No answer after {timeout:g} seconds", -1)
            raise AdbError("The tablet took too long to answer") from error
        except OSError as error:
            self.log.command(line, str(error), -1)
            raise AdbError(f"adb did not run: {error}") from error
        self.log.command(line, done.stdout, done.returncode, poll=poll)
        return Result(done.stdout, done.returncode)

    def read(self, *args: str, serial: str) -> str:
        """Run a command that only reads, and return its output."""
        result = self.run(args, serial=serial)
        if result.returncode != 0:
            raise AdbError(result.output.strip() or f"{command_line(args)} failed")
        return result.output

    def restart_server(self) -> None:
        for command in ("kill-server", "start-server"):
            result = self.run([command])
            if result.returncode != 0:
                raise AdbError(result.output.strip() or f"adb {command} failed")


def command_line(args: Sequence[str]) -> str:
    """The command as a person would type it with one tablet connected."""
    return shlex.join(["adb", *args])
