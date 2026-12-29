"""One process per wallet.dat. Lock file: wallet.dat.lock (flock / msvcrt.locking)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ALREADY_OPEN = "The wallet is already open in another window. Close it and start again."


class AlreadyOpen(Exception):
    """Another process already holds this wallet.dat."""


class InstanceLock:
    def __init__(self, wallet_path: Path) -> None:
        self.path = wallet_path.with_name(wallet_path.name + ".lock")
        self._fd: int | None = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if sys.platform == "win32":
                _lock_windows(fd)
            else:
                _lock_posix(fd)
        except AlreadyOpen:
            os.close(fd)
            raise
        except OSError:
            os.close(fd)
            raise AlreadyOpen(ALREADY_OPEN) from None
        if sys.platform != "win32":
            os.chmod(self.path, 0o600)
        self._fd = fd

    def release(self) -> None:
        if self._fd is None:
            return
        fd = self._fd
        self._fd = None
        try:
            if sys.platform == "win32":
                _unlock_windows(fd)
            else:
                _unlock_posix(fd)
        finally:
            os.close(fd)

    def __enter__(self) -> "InstanceLock":
        self.acquire()
        return self

    def __exit__(self, *exc) -> None:
        self.release()


def _lock_posix(fd: int) -> None:
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise AlreadyOpen(ALREADY_OPEN) from None


def _unlock_posix(fd: int) -> None:
    import fcntl

    fcntl.flock(fd, fcntl.LOCK_UN)


def _lock_windows(fd: int) -> None:
    import msvcrt

    if os.fstat(fd).st_size == 0:
        os.write(fd, b"\0")
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except OSError:
        raise AlreadyOpen(ALREADY_OPEN) from None


def _unlock_windows(fd: int) -> None:
    import msvcrt

    os.lseek(fd, 0, os.SEEK_SET)
    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
