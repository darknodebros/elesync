"""A second EleSync server must not silently share the dashboard port.

On Windows, SO_REUSEADDR lets two processes bind the same address, and
connections then land on either one at random. A stale dashboard left
running answered half the phone's requests (wrong pairing state, old
code). The second server must fail to bind instead.
"""

from __future__ import annotations

import http.server
import unittest

from elesync import web


class TestDashboardPortIsExclusive(unittest.TestCase):
    def test_second_server_on_the_same_port_fails_to_bind(self) -> None:
        first = web.BoundedHTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
        self.addCleanup(first.server_close)
        port = first.server_address[1]

        with self.assertRaises(OSError):
            second = web.BoundedHTTPServer(("127.0.0.1", port), http.server.BaseHTTPRequestHandler)
            second.server_close()

    def test_port_is_free_again_right_after_the_server_closes(self) -> None:
        first = web.BoundedHTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
        port = first.server_address[1]
        first.server_close()

        again = web.BoundedHTTPServer(("127.0.0.1", port), http.server.BaseHTTPRequestHandler)
        again.server_close()


if __name__ == "__main__":
    unittest.main()
