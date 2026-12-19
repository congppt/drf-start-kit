"""Copy a child process stdout and stderr to a rotating log file and to stdout.

The container entrypoint runs this as PID 1 when LOG_FILE is set. It stays
alive as the parent so Docker or Podman signals reach this process, then get
forwarded to Gunicorn or Huey. Each line is written to the log file and to
stdout so `compose logs` still works.

Rotation does not rename a file. The full file keeps its path, and the next
lines go to a new path. Alloy stores its read offset by path, so a restart
after rotation can finish the old file and start the new one.

Why this process exists, and which collection options it replaces, is
recorded in docs/decisions/logtee.md.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

# Signals Docker, Podman, and Gunicorn use for stop, reload, and worker control.
# This process is PID 1, so the kernel delivers them here instead of to the app.
_FORWARDED_SIGNALS = (
    signal.SIGTERM,
    signal.SIGINT,
    signal.SIGHUP,
    signal.SIGQUIT,
    signal.SIGUSR1,
    signal.SIGUSR2,
    signal.SIGWINCH,
)

# Rotate one file at 10 MiB. Keep at most 40 MiB for each log stream.
# When the total is over that, delete the oldest finished file first.
_MAX_BYTES = 10 * 1024 * 1024
_MAX_TOTAL_BYTES = 40 * 1024 * 1024
_READ_SIZE = 64 * 1024


class RotatingLog:
    """Append-only log that rotates by opening a new file.

    The first file is LOG_FILE, for example server.log. Later files are
    server.log.1, server.log.2, and so on. A restart appends to the file
    that was written most recently, so a rename left by an older rotation
    scheme does not make the writer pick the wrong file.
    """

    def __init__(self, path: str) -> None:
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        current = self._current_file()
        if current is None:
            self.current = path
            self._file = open(self.current, "ab")
        elif os.path.getsize(current) >= _MAX_BYTES:
            self.current = current
            self._rotate()
        else:
            self.current = current
            self._file = open(self.current, "ab")
        self._drop_old()

    def write(self, data: bytes) -> None:
        self._file.write(data)
        self._file.flush()
        if self._file.tell() >= _MAX_BYTES:
            self._rotate()

    def close(self) -> None:
        self._file.close()

    def _rotate(self) -> None:
        if hasattr(self, "_file"):
            self._file.close()

        next_generation = max((self._generation(item) for item in self._files()), default=-1) + 1
        self.current = self.path if next_generation == 0 else f"{self.path}.{next_generation}"
        self._file = open(self.current, "ab")
        self._drop_old()

    def _drop_old(self) -> None:
        files = self._files()
        total = sum(os.path.getsize(item) for item in files)
        while total > _MAX_TOTAL_BYTES:
            finished = [item for item in files if item != self.current]
            if not finished:
                return
            oldest = min(
                finished,
                key=lambda item: (os.path.getmtime(item), self._generation(item)),
            )
            total -= os.path.getsize(oldest)
            os.remove(oldest)
            files.remove(oldest)

    def _files(self) -> list[str]:
        directory = Path(self.path).parent
        prefix = Path(self.path).name
        found: list[str] = []
        for entry in directory.iterdir():
            name = entry.name
            if name == prefix or (
                name.startswith(prefix + ".") and name[len(prefix) + 1 :].isdigit()
            ):
                found.append(str(entry))
        return found

    def _generation(self, file_path: str) -> int:
        name = Path(file_path).name
        prefix = Path(self.path).name
        if name == prefix:
            return 0
        return int(name[len(prefix) + 1 :])

    def _current_file(self) -> str | None:
        files = self._files()
        if not files:
            return None
        return max(files, key=lambda item: (os.path.getmtime(item), self._generation(item)))


def main(argv: list[str]) -> int:
    if len(argv) < 4 or argv[2] != "--":
        print("usage: logtee.py LOG_FILE -- command [args...]", file=sys.stderr)
        return 2

    log_file = argv[1]
    command = argv[3:]
    log = RotatingLog(log_file)

    # Merge stderr into the same pipe so Gunicorn boot lines, crash traces,
    # and Django logs all land in the same file.
    app = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if app.stdout is None:
        print("app stdout is unavailable", file=sys.stderr)
        return 1

    def forward(signum: int, _frame: object) -> None:
        if app.poll() is None:
            app.send_signal(signum)

    for signum in _FORWARDED_SIGNALS:
        signal.signal(signum, forward)

    stdout = sys.stdout.buffer
    pending = b""
    while True:
        chunk = app.stdout.read(_READ_SIZE)
        if not chunk:
            break
        pending += chunk
        # Rotate only after a newline. A size check in the middle of a line
        # would leave that line split across two files, and Alloy would not
        # ship the first half because it has no line ending.
        while True:
            newline = pending.find(b"\n")
            if newline < 0:
                break
            line = pending[: newline + 1]
            pending = pending[newline + 1 :]
            log.write(line)
            stdout.write(line)
            stdout.flush()

    if pending:
        log.write(pending)
        stdout.write(pending)
        stdout.flush()

    returncode = app.wait()
    log.close()
    # subprocess reports a signal death as a negative return code.
    # Shells expect 128 plus the signal number.
    if returncode < 0:
        return 128 - returncode
    return returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv))
