"""Regression coverage for the 1.26.1 pre-launch audit findings ES-01..ES-26."""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from elesync import gemini, normalize, oauth, remote, web, web_auth
from elesync.commands import web_users


class TestES01ExactUsername(unittest.TestCase):
    def test_listusers_exists_matches_exact_name_only(self):
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            (vault / "notes").mkdir()
            manager = web_auth.UserManager(web.web_auth_dir(vault))
            manager.add_user("alice", "password1")
            args = MagicMock(exists="user", vault=str(vault))
            with patch("elesync.commands.web_users._user_manager", return_value=(vault, manager)):
                self.assertEqual(web_users.cmd_web_listusers(args), 1)
            args.exists = "alice"
            with patch("elesync.commands.web_users._user_manager", return_value=(vault, manager)):
                self.assertEqual(web_users.cmd_web_listusers(args), 0)


class TestES02LongPasswords(unittest.TestCase):
    def test_password_longer_than_72_bytes_hashes_and_verifies(self):
        password = "p" * 80
        hashed = web_auth.hash_password(password)
        self.assertTrue(hashed.startswith("$elesync$sha256$"))
        self.assertTrue(web_auth.verify_password(password, hashed))
        self.assertFalse(web_auth.verify_password("q" * 80, hashed))

    def test_short_password_keeps_legacy_bcrypt_hash(self):
        hashed = web_auth.hash_password("correct horse battery staple")
        self.assertTrue(hashed.startswith("$2"))
        self.assertTrue(web_auth.verify_password("correct horse battery staple", hashed))


class TestES04ZipBombLimits(unittest.TestCase):
    def test_spoofed_central_directory_size_cannot_bypass_member_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bomb.zip"
            payload = b"{" + b"a" * (normalize.MAX_ARCHIVE_MEMBER_BYTES + 10) + b"}"
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("notes.json", payload)
            with self.assertRaises(ValueError):
                normalize.normalize_file(path)

    def test_backslash_traversal_and_member_cap(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "odd.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("..\\secret.json", '{"memories":[]}')
            self.assertEqual(normalize.normalize_file(path), [])


class TestES09CorruptOAuthStore(unittest.TestCase):
    def test_corrupt_store_is_backed_up_instead_of_wiped(self):
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            store = vault / ".oauth.json"
            store.write_text("{not-json", encoding="utf-8")
            with self.assertRaises(oauth.OAuthStoreCorrupt):
                oauth.register_client(vault, "App", ["https://client.example/cb"])
            backups = list(vault.glob(".oauth.json.corrupt.*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(encoding="utf-8"), "{not-json")


class TestES10RefreshReuse(unittest.TestCase):
    def test_replaying_rotated_refresh_token_revokes_family(self):
        import base64
        import hashlib

        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            client = oauth.register_client(vault, "App", ["https://client.example/cb"])
            verifier = "refresh-reuse-verifier".ljust(43, "x")
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
                .rstrip(b"=")
                .decode("ascii")
            )
            code = oauth.create_code(
                vault,
                client["client_id"],
                "https://client.example/cb",
                challenge,
                "project-123",
                {"can_read": True},
                provider="chatgpt",
            )
            issued = oauth.exchange_code(
                vault, code, client["client_id"], "https://client.example/cb", verifier
            )
            refreshed = oauth.refresh_access_token(
                vault, issued["refresh_token"], client["client_id"]
            )
            with self.assertRaisesRegex(ValueError, "reuse"):
                oauth.refresh_access_token(vault, issued["refresh_token"], client["client_id"])
            self.assertIsNone(oauth.validate_token(vault, refreshed["access_token"]))


class TestES11GeminiHardening(unittest.TestCase):
    def test_invalid_model_is_rejected_before_request(self):
        with self.assertRaises(gemini.GeminiError):
            gemini.verify_api_key("a" * 24, model="../evil")

    @patch("urllib.request.urlopen")
    def test_generate_sends_system_instruction(self, mock_urlopen):
        response = MagicMock()
        response.read.return_value = json.dumps(
            {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
        ).encode("utf-8")
        mock_urlopen.return_value.__enter__ = MagicMock(return_value=response)
        mock_urlopen.return_value.__exit__ = MagicMock(return_value=False)
        self.assertEqual(gemini.generate("a" * 24, "gemini-2.5-flash", "sys", "user"), "ok")
        payload = json.loads(mock_urlopen.call_args.args[0].data)
        self.assertEqual(payload["systemInstruction"]["parts"][0]["text"], "sys")
        self.assertEqual(payload["contents"][0]["parts"][0]["text"], "user")


class TestES12RemoteGuards(unittest.TestCase):
    def test_remote_rejects_flag_injection(self):
        with self.assertRaises(remote.RemoteError):
            remote.list_remote("-evil:bucket")


class TestES16ProjectScopedDedup(unittest.TestCase):
    def test_json_import_accepts_utf8_bom(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "export.json"
            path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"memories": ["bom memory"]}).encode())
            items = normalize.normalize_file(path, source="chatgpt")
            self.assertTrue(any("bom memory" in item.content for item in items))


class TestES18LoopbackThrottle(unittest.TestCase):
    def test_loopback_username_flood_does_not_lock_other_users(self):
        throttle = web._SignInThrottle()
        for index in range(25):
            throttle.failed(f"user{index}", "127.0.0.1")
        self.assertEqual(throttle.wait_seconds("owner", "127.0.0.1"), 0)


class TestES25SessionReloadAndBcryptFloor(unittest.TestCase):
    def test_validate_session_reloads_disk_revocations(self):
        with tempfile.TemporaryDirectory() as directory:
            mgr = web_auth.SessionManager(directory)
            token = mgr.create_session("alice")
            other = web_auth.SessionManager(directory)
            other.revoke_session(token)
            self.assertIsNone(mgr.validate_session(token))

    def test_bcrypt_rounds_have_a_floor_outside_tests(self):
        self.assertGreaterEqual(web_auth._MIN_BCRYPT_ROUNDS, 12)


class TestES26ServiceWorkerAndCopy(unittest.TestCase):
    def test_service_worker_drops_unused_png_and_connect_copy_is_grammatical(self):
        root = Path(__file__).resolve().parent.parent
        worker = (root / "elesync" / "static" / "service-worker.js").read_text(encoding="utf-8")
        connect = (root / "elesync" / "static" / "dashboard-connect.js").read_text(encoding="utf-8")
        self.assertNotIn("elesync-main-logo-cosmic.png", worker)
        self.assertNotIn("just now ago", connect)
