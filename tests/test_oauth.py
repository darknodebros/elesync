import base64
import hashlib
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from elesync import oauth


class TestOAuthFoundation(unittest.TestCase):
    def test_registration_transactions_are_serialized_across_processes(self):
        with tempfile.TemporaryDirectory() as vault:
            script = (
                "from elesync.oauth import register_client; import sys; "
                "register_client(sys.argv[1], 'test', ['https://client.example/cb'])"
            )
            processes = [
                subprocess.Popen(
                    [sys.executable, "-c", script, vault],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                for _ in range(8)
            ]
            failures = []
            try:
                for process in processes:
                    _stdout, stderr = process.communicate(timeout=60)
                    if process.returncode != 0:
                        failures.append(stderr.strip() or f"exit {process.returncode}")
            finally:
                for process in processes:
                    if process.poll() is None:
                        process.kill()
                        process.communicate(timeout=10)
            self.assertEqual(failures, [])
            self.assertEqual(len(oauth._load(vault)["clients"]), 8)

    def test_tokens_are_bound_to_the_authorized_resource(self):
        with tempfile.TemporaryDirectory() as vault:
            client = oauth.register_client(vault, "client", ["https://client.example/cb"])
            verifier = "test-verifier-with-enough-entropy".ljust(43, "x")
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                .rstrip(b"=")
                .decode()
            )
            resource = "https://server.example/mcp"
            code = oauth.create_code(
                vault,
                client["client_id"],
                "https://client.example/cb",
                challenge,
                "project",
                {"can_read": True},
                resource=resource,
            )
            with self.assertRaises(ValueError):
                oauth.exchange_code(
                    vault,
                    code,
                    client["client_id"],
                    "https://client.example/cb",
                    verifier,
                    expected_resource="https://other.example/mcp",
                )
            issued = oauth.exchange_code(
                vault,
                code,
                client["client_id"],
                "https://client.example/cb",
                verifier,
                expected_resource=resource,
            )
            self.assertIsNotNone(oauth.validate_token(vault, issued["access_token"], resource))
            self.assertIsNone(oauth.validate_token(vault, issued["access_token"], ""))
            self.assertIsNone(
                oauth.validate_token(vault, issued["access_token"], "https://other.example/mcp")
            )
            with self.assertRaises(ValueError):
                oauth.refresh_access_token(
                    vault,
                    issued["refresh_token"],
                    client["client_id"],
                    expected_resource="https://other.example/mcp",
                )

    def test_legacy_token_is_not_valid_for_external_resource(self):
        with tempfile.TemporaryDirectory() as vault:
            client = oauth.register_client(vault, "client", ["https://client.example/cb"])
            verifier = "legacy-verifier".ljust(43, "x")
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                .rstrip(b"=")
                .decode()
            )
            code = oauth.create_code(
                vault,
                client["client_id"],
                "https://client.example/cb",
                challenge,
                "project",
                {"can_read": True},
            )
            issued = oauth.exchange_code(
                vault, code, client["client_id"], "https://client.example/cb", verifier
            )
            self.assertIsNone(
                oauth.validate_token(vault, issued["access_token"], "https://server.example/mcp")
            )
            with self.assertRaises(ValueError):
                oauth.refresh_access_token(
                    vault,
                    issued["refresh_token"],
                    client["client_id"],
                    expected_resource="https://server.example/mcp",
                )

    def test_registration_rejects_unsafe_redirects(self):
        with tempfile.TemporaryDirectory() as vault:
            for uri in (
                "http://attacker.example/callback",
                "javascript://example/callback",
                "https://user@example.com/callback",
                "https://example.com/callback#fragment",
            ):
                with self.subTest(uri=uri), self.assertRaises(ValueError):
                    oauth.register_client(vault, "client", [uri])

    def test_registration_accepts_https_and_explicit_loopback_redirects(self):
        with tempfile.TemporaryDirectory() as vault:
            for uri in (
                "https://example.com/callback",
                "http://127.0.0.1:6276/callback",
                "http://[::1]:6276/callback",
                "http://localhost:6276/callback",
                "http://127.0.0.1/callback",
            ):
                with self.subTest(uri=uri):
                    self.assertIn("client_id", oauth.register_client(vault, "client", [uri]))

    def test_native_redirect_port_may_change_but_path_and_host_must_match(self):
        self.assertFalse(
            oauth.redirect_matches("javascript://example/cb", "javascript://example/cb")
        )
        self.assertFalse(
            oauth.redirect_matches("https://user@example.com/cb", "https://user@example.com/cb")
        )
        self.assertTrue(oauth.redirect_matches("http://127.0.0.1/cb", "http://127.0.0.1:51312/cb"))
        self.assertFalse(
            oauth.redirect_matches("http://127.0.0.1/cb", "http://127.0.0.1:51312/other")
        )
        self.assertFalse(oauth.redirect_matches("http://127.0.0.1/cb", "http://127.0.0.2:51312/cb"))
        self.assertFalse(
            oauth.redirect_matches("https://example.com/cb", "https://example.com:443/cb")
        )

    def test_pkce_code_exchange_and_revoke(self):
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            client = oauth.register_client(vault, "Grok", ["https://client.example/callback"])
            verifier = "test-verifier-with-enough-entropy".ljust(43, "x")
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
                .rstrip(b"=")
                .decode("ascii")
            )
            code = oauth.create_code(
                vault,
                client["client_id"],
                "https://client.example/callback",
                challenge,
                "project-123",
                {"can_read": True, "can_write": False},
            )
            token = oauth.exchange_code(
                vault,
                code,
                client["client_id"],
                "https://client.example/callback",
                verifier,
            )
            access = oauth.validate_token(vault, token["access_token"])
            self.assertEqual(access["project_id"], "project-123")
            self.assertFalse(access["permissions"]["can_write"])
            self.assertIn("refresh_token", token)
            self.assertTrue(oauth.revoke_token(vault, token["access_token"]))
            self.assertIsNone(oauth.validate_token(vault, token["access_token"]))
            with self.assertRaisesRegex(ValueError, "refresh token"):
                oauth.refresh_access_token(vault, token["refresh_token"], client["client_id"])

    def test_authorized_providers_follow_live_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            self.assertEqual(oauth.authorized_providers(vault), set())
            client = oauth.register_client(vault, "ChatGPT", ["https://client.example/callback"])
            verifier = "test-verifier-with-enough-entropy".ljust(43, "x")
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
                .rstrip(b"=")
                .decode("ascii")
            )
            code = oauth.create_code(
                vault,
                client["client_id"],
                "https://client.example/callback",
                challenge,
                "project-123",
                {"can_read": True},
                provider="ChatGPT",
            )
            oauth.exchange_code(
                vault, code, client["client_id"], "https://client.example/callback", verifier
            )
            self.assertEqual(oauth.authorized_providers(vault), {"chatgpt"})
            oauth.revoke_project_authorizations(vault, "project-123", "chatgpt")
            self.assertEqual(oauth.authorized_providers(vault), set())

    def test_wrong_pkce_verifier_cannot_exchange_code(self):
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            client = oauth.register_client(vault, "Grok", ["https://client.example/callback"])
            verifier = "correct-verifier".ljust(43, "x")
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
                .rstrip(b"=")
                .decode("ascii")
            )
            code = oauth.create_code(
                vault,
                client["client_id"],
                "https://client.example/callback",
                challenge,
                "project-123",
                {"can_read": True},
            )
            with self.assertRaisesRegex(ValueError, "PKCE"):
                oauth.exchange_code(
                    vault,
                    code,
                    client["client_id"],
                    "https://client.example/callback",
                    "wrong-verifier",
                )

    def test_authorization_code_is_single_use_under_concurrency(self):
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            client = oauth.register_client(vault, "Concurrent", ["https://client.example/cb"])
            verifier = "concurrent-verifier".ljust(43, "x")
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
            )
            barrier = threading.Barrier(2)

            def exchange():
                barrier.wait()
                try:
                    oauth.exchange_code(
                        vault,
                        code,
                        client["client_id"],
                        "https://client.example/cb",
                        verifier,
                    )
                    return True
                except ValueError:
                    return False

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _index: exchange(), range(2)))
            self.assertEqual(sorted(results), [False, True])

    def test_refresh_token_rotates_and_keeps_connection_active(self):
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            client = oauth.register_client(vault, "Durable", ["https://client.example/cb"])
            verifier = "refresh-verifier".ljust(43, "x")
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

            self.assertNotEqual(refreshed["access_token"], issued["access_token"])
            self.assertEqual(
                oauth.validate_token(vault, refreshed["access_token"])["provider"], "chatgpt"
            )
            self.assertTrue(oauth.has_active_authorization(vault))
            with self.assertRaisesRegex(ValueError, "refresh token"):
                oauth.refresh_access_token(vault, issued["refresh_token"], client["client_id"])

    def test_revoke_project_authorizations_invalidates_access_and_refresh_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            client = oauth.register_client(vault, "Claude", ["https://client.example/cb"])
            verifier = "project-revocation-verifier".ljust(43, "x")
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
                {"can_read": True, "can_write": True},
                provider="claude",
            )
            issued = oauth.exchange_code(
                vault, code, client["client_id"], "https://client.example/cb", verifier
            )

            self.assertEqual(oauth.revoke_project_authorizations(vault, "project-123", "claude"), 2)
            self.assertIsNone(oauth.validate_token(vault, issued["access_token"]))
            with self.assertRaisesRegex(ValueError, "refresh token"):
                oauth.refresh_access_token(vault, issued["refresh_token"], client["client_id"])

    def test_parallel_client_registration_does_not_lose_records(self):
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            with ThreadPoolExecutor(max_workers=8) as pool:
                clients = list(
                    pool.map(
                        lambda index: oauth.register_client(
                            vault, f"Client {index}", [f"https://client{index}.example/cb"]
                        ),
                        range(24),
                    )
                )
            stored = oauth._load(vault)
            self.assertEqual(len(stored["clients"]), 24)
            self.assertEqual({item["client_id"] for item in clients}, set(stored["clients"]))


if __name__ == "__main__":
    unittest.main()


class TestOAuthResourceErrors(unittest.TestCase):
    """A server without ELESYNC_MCP_RESOURCE says so instead of 'does not match'."""

    def test_unset_resource_names_the_variable(self):
        from elesync import web

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ELESYNC_MCP_RESOURCE", None)
            with self.assertRaisesRegex(ValueError, "ELESYNC_MCP_RESOURCE"):
                web._require_oauth_resource(None)

    def test_mismatched_resource_is_reported_as_a_mismatch(self):
        from elesync import web

        url = "https://vault.example.ts.net/mcp"
        with mock.patch.dict(os.environ, {"ELESYNC_MCP_RESOURCE": url}):
            self.assertEqual(web._require_oauth_resource(None), url)
            self.assertEqual(web._require_oauth_resource(url), url)
            with self.assertRaisesRegex(ValueError, "does not match"):
                web._require_oauth_resource("https://other.example/mcp")
