"""Private synthetic vaults. No connection to a public tunnel provider."""

import http.client
import json
import tempfile
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

from elesync import web, web_auth
from elesync.store import MemoryStore
from elesync.tunnel import TunnelManager


class RemoteBoundary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.directory = web.web_auth_dir(self.root)
        self.cli = web_auth.UserManager(self.directory)
        self.cli.add_user("owner", "synthetic-password")
        state = patch.object(web, "_state", web._ServerState())
        state.start()
        self.addCleanup(state.stop)
        self.start()
        self.addCleanup(self.stop)

    def start(self):
        state = web._state
        state.store = MemoryStore(self.root)
        state.vault_dir = str(self.root)
        state.user_mgr = web_auth.UserManager(self.directory)
        state.session_mgr = web_auth.SessionManager(self.directory, require_existing_user=True)
        self.server = HTTPServer(("127.0.0.1", 0), web._Handler)
        state.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        web._state.tunnel_manager.stop()
        web._state.store.close()

    def request(self, path="/api/vault", cookie="", login=False, remote=True):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        headers = {"Cookie": cookie}
        if remote:
            headers.update({"X-Forwarded-For": "192.0.2.3", "X-Forwarded-Proto": "https"})
        try:
            body = (
                json.dumps({"username": "owner", "password": "synthetic-password"})
                if login
                else None
            )
            conn.request("POST" if login else "GET", path, body=body, headers=headers)
            response = conn.getresponse()
            response.read()
            return response.status, response.getheader("Set-Cookie", "").split(";")[0]
        finally:
            conn.close()

    def test_external_cookie_revocation_and_restart(self):
        self.assertEqual(self.request()[0], 401)
        self.assertEqual(self.request("/mcp")[0], 401)
        status, cookie = self.request("/api/login", login=True)
        self.assertEqual(status, 200)
        self.assertEqual(self.request(cookie=cookie)[0], 200)
        self.cli.remove_user("owner")
        self.assertEqual(self.request(cookie=cookie)[0], 403)
        self.assertEqual(self.request(remote=False)[0], 200)
        self.stop()
        self.start()
        self.assertEqual(self.request()[0], 403)
        self.assertEqual(self.request(cookie=cookie)[0], 403)
        self.cli.add_user("owner", "different-password")
        self.assertEqual(self.request(cookie=cookie)[0], 401)

    def test_reset_revokes_cookie_even_after_restart(self):
        status, cookie = self.request("/api/login", login=True)
        self.assertEqual(status, 200)
        self.cli.add_user("owner", "new-synthetic-password")
        self.assertEqual(self.request(cookie=cookie)[0], 401)
        self.assertEqual(self.request("/api/login", login=True)[0], 401)
        self.stop()
        self.start()
        self.assertEqual(self.request(cookie=cookie)[0], 401)

    def test_idle_tunnel_stops_without_another_request(self):
        manager = web._state.tunnel_manager
        for disable in (False, True):
            with self.subTest(disable=disable):
                self.cli.add_user("owner", "synthetic-password")
                process = Mock()
                process.poll.return_value = None
                process.stdout = iter(["ready https://test.lhr.life\n"])
                stopped = threading.Event()
                process.terminate.side_effect = stopped.set
                with (
                    patch.object(manager, "is_ssh_available", return_value=True),
                    patch("elesync.tunnel.subprocess.Popen", return_value=process),
                ):
                    self.assertTrue(manager.start(web._state.port))
                    if disable:
                        web._state.session_mgr = None
                    else:
                        self.cli.remove_user("owner")
                    self.assertTrue(stopped.wait(4))
                    self.assertFalse(manager.status()["active"])
                    self.assertFalse(manager.start(web._state.port))

    def test_missing_auth_callback_cannot_spawn_ssh(self):
        with patch("elesync.tunnel.subprocess.Popen") as launch:
            self.assertFalse(TunnelManager().start(7477))
            launch.assert_not_called()
