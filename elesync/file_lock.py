"""Exclusive lock files shared between EleSync processes.

POSIX ``flock`` waits for as long as the lock is held. On Windows,
``msvcrt.locking(LK_LOCK)`` gives up after about ten one-second retries and
raises ``OSError`` (EDEADLOCK), so a second process failed whenever another
held the vault for longer than that (a long import, reindex or backup). Here
Windows polls with ``LK_NBLCK`` instead and, like ``flock``, never gives up.
"""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

_log = logging.getLogger("elesync.file_lock")

_BUSY_ERRNOS = {errno.EACCES, errno.EDEADLK, getattr(errno, "EDEADLOCK", errno.EDEADLK)}
_FIRST_DELAY = 0.01
_MAX_DELAY = 0.25
_SLOW_WAIT_SECONDS = 10.0


def _lock_windows(
    fd: int,
    locking: Callable[[int, int, int], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Take a one-byte lock at offset 0 of ``fd``, waiting as long as it takes."""
    if locking is None:
        import msvcrt

        locking = msvcrt.locking  # type: ignore[attr-defined]
        nonblocking = msvcrt.LK_NBLCK  # type: ignore[attr-defined]
    else:
        nonblocking = 2  # msvcrt.LK_NBLCK
    started = clock()
    delay = _FIRST_DELAY
    warned = False
    while True:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            locking(fd, nonblocking, 1)
            return
        except OSError as exc:
            if exc.errno not in _BUSY_ERRNOS:
                raise
        if not warned and clock() - started >= _SLOW_WAIT_SECONDS:
            _log.warning("still waiting for a lock held by another EleSync process")
            warned = True
        sleep(delay)
        delay = min(delay * 2, _MAX_DELAY)


@contextlib.contextmanager
def exclusive_file_lock(path: str | Path) -> Iterator[None]:
    """Hold an exclusive lock on ``path`` (created if missing) for the block."""
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        # sys.platform, not os.name: mypy only narrows platform checks written this way, so the
        # fcntl branch is skipped when type-checking on Windows and the msvcrt one on POSIX.
        if sys.platform == "win32":
            import msvcrt

            if os.fstat(fd).st_size == 0:
                os.write(fd, b"0")
            _lock_windows(fd)
            try:
                yield
            finally:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
