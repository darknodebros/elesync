"""Public dashboard contract on disposable vaults with real authenticated encryption."""

import http.client
import json
import tempfile
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import patch

from elesync import archive, crypto, vault_security, web, web_auth
from elesync.models import MemoryItem
from elesync.store import MemoryStore


class VaultSecurity(unittest.TestCase):
    phrase = "temporary recovery phrase"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(crypto, "default_limits", return_value=(2, 8 << 20)))
        self.enterContext(patch.object(web, "_state", web._ServerState()))
        self.enterContext(patch.object(web, "_record_vault_copy"))
        state = web._state
        state.store = MemoryStore(self.root)
        self.addCleanup(lambda: web._state.store.close())
        state.vault_dir = str(self.root)
        state.store.upsert(MemoryItem("private instance text"))
        state.store.create_project("private project")
        auth = web.web_auth_dir(self.root)
        state.user_mgr = web_auth.UserManager(auth)
        state.session_mgr = web_auth.SessionManager(auth, require_existing_user=True)
        state.user_mgr.add_user("admin", "test-dashboard", role="admin")
        self.token = state.session_mgr.create_session("admin")
        server = HTTPServer(("127.0.0.1", 0), web._Handler)
        self.port = server.server_port
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()

    def call(self, action=None, headers=None, **values):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {
            "Cookie": "ele_session=" + self.token,
            "X-EleSync-CSRF": web._csrf_token_for(self.token),
            "Content-Type": "application/json",
        }
        h.update(headers or {})
        data = {
            "vault": str(self.root),
            "password": "test-dashboard",
            "action": action,
            "new": self.phrase,
            "confirmation": self.phrase,
            **values,
        }
        try:
            conn.request(
                "POST" if action else "GET",
                "/api/vault/security",
                json.dumps(data) if action else None,
                h,
            )
            r = conn.getresponse()
            return r.status, json.loads(r.read())
        finally:
            conn.close()

    def success(self, *args, **kw):
        status, res = self.call(*args, **kw)
        self.assertEqual(status, 200, res)
        self.assertNotIn("key", res)
        return res

    def test_round_trip(self):
        self.assertFalse(self.success()["encrypted"])
        result = self.success("encrypt")
        self.assertTrue(result["encrypted"])
        self.assertTrue(self.success()["last_verified"])
        self.assertFalse(list(self.root.glob("index.db*")))
        self.assertFalse(list((self.root / "notes").glob("*.md")))
        self.assertFalse((self.root / "projects.json").exists())
        self.assertTrue((self.root / "projects.json.enc").exists())
        self.assertNotIn(b"private instance text", Path(result["backup_path"]).read_bytes())
        self.assertEqual(self.call("decrypt", current="bad")[0], 409)
        self.assertTrue(self.success()["encrypted"])
        other = "another temporary phrase"
        self.success("rotate", current=self.phrase, new=other, confirmation=other)
        self.assertEqual(self.call("decrypt", current=self.phrase)[0], 409)
        self.assertFalse(self.success("decrypt", current=other)["encrypted"])
        self.assertEqual(web._state.store.all()[0].content, "private instance text")
        self.assertEqual(web._state.store.projects()[0]["name"], "private project")

    def test_local_admin_and_fresh_session(self):
        for headers in [
            {"X-Forwarded-For": "127.0.0.1"},
            {"X-EleSync-CSRF": ""},
            {"Origin": "https://other.invalid"},
        ]:
            self.assertEqual(self.call("encrypt", headers)[0], 403)
        self.assertEqual(self.call("encrypt", vault="another")[0], 403)
        self.assertEqual(self.call("encrypt", password="incorrect")[0], 403)
        self.assertEqual(self.call("encrypt", {"Cookie": ""})[0], 401)
        web._state.user_mgr.add_user("viewer", "another password", role="viewer")
        self.token = web._state.session_mgr.create_session("viewer")
        self.assertEqual(self.call("encrypt")[0], 403)
        self.assertFalse(crypto.is_encrypted(self.root))

    def test_conflicting_handle(self):
        with MemoryStore(self.root):
            self.assertEqual(self.call("encrypt")[0], 409)
        self.assertFalse(self.success()["encrypted"])

    def test_backup_verification_failure(self):
        with patch.object(archive, "read", return_value={}):
            self.assertEqual(self.call("encrypt")[0], 409)
        self.assertFalse(crypto.is_encrypted(self.root))
        self.assertFalse(list(self.root.rglob("*.eleb")))
        self.assertEqual(web._state.store.all()[0].content, "private instance text")

    def test_lock(self):
        self.success("encrypt")
        self.assertTrue(self.success("lock")["locked"])
        self.assertIsNone(web._state.session_mgr.validate_session(self.token))
        self.assertIsNone(web._state.store.key)

    def test_failed_install_rolls_back(self):
        target = self.root / "old"
        stage = self.root / "next"
        target.mkdir()
        stage.mkdir()
        (stage / "notes").mkdir()
        (stage / "projects.json").write_text("new")
        original = Path.rename

        def fail(path, dest):
            if path == stage / "projects.json":
                raise OSError("disconnected")
            return original(path, dest)

        with patch.object(Path, "rename", fail), self.assertRaises(OSError):
            vault_security._publish(self.root, stage, target, ["notes", "projects.json"])
        self.assertTrue(list((self.root / "notes").glob("*.md")))
        self.assertIn("private project", (self.root / "projects.json").read_text())

    def test_interrupted_change_blocks_reopen(self):
        (self.root / ".vault-transition").mkdir()
        with self.assertRaises(vault_security.MaintenanceError):
            MemoryStore(self.root)

    def test_encrypted_copy_keeps_source_plain(self):
        self.assertEqual(self.call("encrypt", confirmation="different")[0], 409)
        self.assertTrue(Path(self.success("backup")["backup_path"]).is_file())
        self.assertFalse(self.success()["encrypted"])

    def test_empty_vault_can_be_protected_before_first_note(self):
        with tempfile.TemporaryDirectory() as folder:
            with MemoryStore(folder) as store:
                _, key = vault_security.change(store, "encrypt", "", self.phrase, self.phrase)
            self.assertTrue(web._web_verify_key(Path(folder), key))
            self.assertFalse(web._web_verify_key(Path(folder), bytes(32)))
            with MemoryStore(folder, key=key) as protected:
                self.assertTrue(protected.encrypted)
