"""The record of every adb command: what ran, and what came back."""

import contextlib
import os
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

MAX_FILE_BYTES = 2_000_000


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "cinder"


class CommandLog:
    """Keeps this session's entries in memory and adds them all to a file.

    Any thread may write. Listeners are called on the thread that wrote.
    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or state_dir() / "commands.log"
        self._lock = threading.Lock()
        self._entries: list[str] = []
        self._listeners: list[Callable[[str], None]] = []
        self._last_poll: tuple[str, str] | None = None

    def add_listener(self, listener: Callable[[str], None]) -> None:
        self._listeners.append(listener)

    def text(self) -> str:
        with self._lock:
            return "".join(self._entries)

    def command(
        self, line: str, output: str, returncode: int, *, poll: bool = False
    ) -> None:
        """Record a command. A poll is left out while its result stays the same."""
        output = output.strip()
        if poll:
            if self._last_poll == (line, output):
                return
            self._last_poll = (line, output)
        entry = f"$ {line}\n"
        if output:
            entry += f"{output}\n"
        if returncode != 0:
            entry += f"[exit code {returncode}]\n"
        self._add(entry)

    def note(self, message: str) -> None:
        self._add(f"# {message}\n")

    def _add(self, entry: str) -> None:
        entry = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {entry}"
        with self._lock:
            self._entries.append(entry)
            # A full disk mustn't stop a restore. The entry is still in the app.
            with contextlib.suppress(OSError):
                self._write(entry)
        for listener in self._listeners:
            listener(entry)

    def _write(self, entry: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and self.path.stat().st_size > MAX_FILE_BYTES:
            self.path.replace(self.path.with_suffix(".log.old"))
        with self.path.open("a", encoding="utf-8") as file:
            file.write(entry)
