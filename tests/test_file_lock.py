"""The shared vault lock waits for its holder instead of giving up.

On Windows, ``msvcrt.locking(LK_LOCK)`` raised EDEADLOCK after about ten
seconds, so the MCP server or CLI failed while the dashboard ran a long
import, reindex or backup. The lock now waits as long as POSIX ``flock`` does.
"""

from __future__ import annotations

import errno
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from elesync import file_lock
from elesync.file_lock import exclusive_file_lock


class TestWindowsLockLoop(unittest.TestCase):
    """Drives the Windows retry loop with a fake ``msvcrt.locking``."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fd = os.open(Path(tmp.name) / "lock", os.O_CREAT | os.O_RDWR)
        self.addCleanup(os.close, self.fd)

    def test_keeps_waiting_past_ten_seconds(self) -> None:
        now = [0.0]
        calls = []

        def busy_for_a_minute(fd, mode, nbytes):
            calls.append(mode)
            if now[0] < 60:
                raise OSError(errno.EDEADLK, "Resource deadlock avoided")

        def fake_sleep(seconds):
            now[0] += seconds

        with self.assertLogs("elesync.file_lock", level="WARNING") as logs:
            file_lock._lock_windows(
                self.fd, locking=busy_for_a_minute, sleep=fake_sleep, clock=lambda: now[0]
            )

        self.assertGreaterEqual(now[0], 60)
        self.assertEqual(len(logs.records), 1)  # one "still waiting" note, not a flood
        self.assertTrue(all(mode == 2 for mode in calls))  # LK_NBLCK, never LK_LOCK

    def test_access_denied_also_means_busy(self) -> None:
        attempts = iter([OSError(errno.EACCES, "Permission denied"), None])

        def locking(fd, mode, nbytes):
            outcome = next(attempts)
            if outcome:
                raise outcome

        file_lock._lock_windows(self.fd, locking=locking, sleep=lambda s: None)

    def test_other_errors_are_raised(self) -> None:
        def locking(fd, mode, nbytes):
            raise OSError(errno.EBADF, "Bad file descriptor")

        with self.assertRaises(OSError):
            file_lock._lock_windows(self.fd, locking=locking, sleep=lambda s: None)


class TestExclusiveFileLock(unittest.TestCase):
    def test_second_holder_waits_for_the_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".project-write.lock"
            held = threading.Event()
            release = threading.Event()
            order = []

            def first():
                with exclusive_file_lock(path):
                    held.set()
                    release.wait(5)
                    order.append("first released")

            thread = threading.Thread(target=first)
            thread.start()
            self.assertTrue(held.wait(5))
            threading.Timer(0.3, release.set).start()
            started = time.monotonic()
            with exclusive_file_lock(path):
                order.append("second acquired")
            thread.join(5)

            self.assertEqual(order, ["first released", "second acquired"])
            self.assertGreaterEqual(time.monotonic() - started, 0.25)

    def test_windows_lock_byte_write_survives_a_busy_range(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".oauth.lock"
            fd = os.open(path, os.O_CREAT | os.O_RDWR)
            try:
                writes = {"count": 0}
                real_write = os.write

                def busy_then_initialized(target_fd: int, data: bytes) -> int:
                    writes["count"] += 1
                    if writes["count"] == 1:
                        # Another process published the lock byte and holds the range.
                        real_write(target_fd, b"0")
                        raise OSError(errno.EACCES, "Permission denied")
                    return real_write(target_fd, data)

                with mock.patch.object(file_lock.os, "write", side_effect=busy_then_initialized):
                    file_lock._ensure_windows_lock_byte(fd)

                self.assertGreater(path.stat().st_size, 0)
                self.assertEqual(writes["count"], 1)
            finally:
                os.close(fd)

    def test_lock_is_released_when_the_block_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".oauth.lock"
            with self.assertRaises(RuntimeError), exclusive_file_lock(path):
                raise RuntimeError("boom")
            with mock.patch.object(file_lock, "_SLOW_WAIT_SECONDS", 0.0):
                with exclusive_file_lock(path):
                    pass


if __name__ == "__main__":
    unittest.main()
