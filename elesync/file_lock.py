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
_LOCK_BYTE_WAIT_SECONDS = 2.0


def _ensure_windows_lock_byte(fd: int) -> None:
    """Make sure byte 0 exists so ``msvcrt.locking`` can take the range.

    ``msvcrt.locking`` locks a byte range, so the lock file must already contain
    that byte. Initialising it is racy: process B can observe size 0, then
    process A writes the byte and locks it. Writing into the locked range raises
    ``PermissionError`` on Windows, which used to crash OAuth workers. If the
    write fails because the range is busy, wait until the holder has published
    the byte, then continue and take the lock normally.
    """
    deadline = time.monotonic() + _LOCK_BYTE_WAIT_SECONDS
    delay = _FIRST_DELAY
    while True:
        os.lseek(fd, 0, os.SEEK_SET)
        if os.fstat(fd).st_size > 0:
            return
        try:
            os.write(fd, b"0")
            return
        except OSError as exc:
            if os.fstat(fd).st_size > 0:
                return
            if exc.errno not in _BUSY_ERRNOS or time.monotonic() >= deadline:
                raise
            time.sleep(delay)
            delay = min(delay * 2, _MAX_DELAY)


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
    lock_path = Path(path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        # sys.platform, not os.name: mypy only narrows platform checks written this way, so the
        # fcntl branch is skipped when type-checking on Windows and the msvcrt one on POSIX.
        if sys.platform == "win32":
            import msvcrt

            _ensure_windows_lock_byte(fd)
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
