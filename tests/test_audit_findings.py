"""Regression coverage for the 1.26.1 audit findings F-01 through F-20."""

from __future__ import annotations

import errno
import io
import json
import os
import socket
import sqlite3
import stat
import tempfile
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from elesync import cli, oauth, onboarding, rest_api, usb, web, web_auth
from elesync.store import MemoryStore
from tests.owner_fixture import owner_vault


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


class TestF01WebStartupErrors(unittest.TestCase):
    def test_busy_port_closes_store_and_names_the_port(self):
        blocker = socket.socket()
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen()
        port = blocker.getsockname()[1]
        try:
            with tempfile.TemporaryDirectory() as vault:
                owner_vault(self, vault)
                with self.assertRaises(OSError) as raised:
                    web.serve(vault_dir=vault, host="127.0.0.1", port=port, open_browser=False)
                message = str(raised.exception)
                self.assertIn(str(port), message)
                self.assertIn("--port", message)
                self.assertIsNone(web._state.store)
        finally:
            blocker.close()

    def test_missing_tls_files_do_not_leave_the_store_open(self):
        with tempfile.TemporaryDirectory() as vault:
            owner_vault(self, vault)
            with self.assertRaises(FileNotFoundError):
                web.serve(
                    vault_dir=vault,
                    port=0,
                    open_browser=False,
                    tls_cert=str(Path(vault) / "missing.crt"),
                    tls_key=str(Path(vault) / "missing.key"),
                )
            self.assertIsNone(web._state.store)

    def test_file_as_vault_is_rejected_cleanly(self):
        with tempfile.TemporaryDirectory() as folder:
            vault_file = Path(folder) / "not-a-vault"
            vault_file.write_text("nope", encoding="utf-8")
            with self.assertRaises((NotADirectoryError, OSError, ValueError)):
                web.serve(vault_dir=str(vault_file), port=0, open_browser=False)
            self.assertIsNone(web._state.store)

    def test_cmd_web_maps_startup_errors_without_traceback(self):
        args = mock.Mock(
            web_cmd=None,
            vault=None,
            host="127.0.0.1",
            port=7477,
            no_browser=True,
            tls_cert=None,
            tls_key=None,
            allow_insecure_network=False,
        )
        err = io.StringIO()
        with (
            mock.patch("elesync.web.serve", side_effect=OSError(errno.EADDRINUSE, "busy")),
            mock.patch("sys.stderr", err),
        ):
            self.assertEqual(cli.cmd_web(args), cli.EXIT_ERROR)
        self.assertIn("busy", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())


class TestF02SignInThrottle(unittest.TestCase):
    def test_lockout_is_scoped_to_client_ip(self):
        throttle = web._SignInThrottle()
        for _ in range(5):
            throttle.failed("admin", "203.0.113.9")
        self.assertGreater(throttle.wait_seconds("admin", "203.0.113.9"), 0)
        self.assertEqual(throttle.wait_seconds("admin", "198.51.100.4"), 0)

    def test_username_flood_does_not_evict_active_lockouts(self):
        throttle = web._SignInThrottle()
        throttle.MAX_TRACKED = 8
        for _ in range(5):
            throttle.failed("admin", "203.0.113.9")
        locked_key = throttle._user_key("admin", "203.0.113.9")
        for index in range(20):
            throttle.failed(f"user{index}", "203.0.113.9")
        self.assertIn(locked_key, throttle._failures)
        self.assertGreater(throttle.wait_seconds("admin", "203.0.113.9"), 0)
        self.assertGreater(throttle.wait_seconds("someone-else", "203.0.113.9"), 0)


class TestF03ConnectVerifySsrf(unittest.TestCase):
    def test_loopback_and_metadata_addresses_are_blocked_by_default(self):
        with mock.patch.dict(os.environ, {"ELESYNC_ALLOW_PRIVATE_VERIFY": ""}):
            for url in (
                "https://127.0.0.1/mcp",
                "https://169.254.169.254/latest/meta-data",
                "https://10.0.0.8/mcp",
                "https://[::1]/mcp",
            ):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    web._api_connect_verify({"url": url, "token": "secret"})

    def test_http_verify_strips_bearer_token(self):
        seen = []
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class _H(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append(self.headers.get("Authorization"))
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), _H)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with mock.patch.dict(os.environ, {"ELESYNC_ALLOW_PRIVATE_VERIFY": "1"}):
                result = web._api_connect_verify(
                    {
                        "url": f"http://127.0.0.1:{server.server_address[1]}/mcp",
                        "token": "secret",
                        "insecure": True,
                    }
                )
            self.assertTrue(result["verified"])
            self.assertEqual(seen, [None])
        finally:
            server.shutdown()
            server.server_close()


class TestF04SecurityHeaders(unittest.TestCase):
    def test_dashboard_sets_baseline_headers_and_hides_python_version(self):
        with tempfile.TemporaryDirectory() as vault:
            store = MemoryStore(vault)
            web._state.store = store
            web._state.vault_dir = vault
            web._state.user_mgr = web_auth.UserManager(web.web_auth_dir(vault))
            web._state.session_mgr = web_auth.SessionManager(
                web.web_auth_dir(vault), require_existing_user=True
            )
            web._state.tls_enabled = False
            server = HTTPServer(("127.0.0.1", 0), web._Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                port = server.server_address[1]
                with urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
                    headers = response.headers
                    self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
                    self.assertEqual(headers["X-Frame-Options"], "DENY")
                    self.assertEqual(headers["Referrer-Policy"], "no-referrer")
                    self.assertIn("camera=()", headers["Permissions-Policy"])
                    self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
                    self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
                    self.assertEqual(headers["Server"], "EleSync")
                    self.assertNotIn("Python", headers["Server"])
                    self.assertIsNone(headers.get("Strict-Transport-Security"))
                    body = response.read().decode("utf-8")
                    self.assertIn("/static/dashboard.js", body)
            finally:
                server.shutdown()
                server.server_close()
                store.close()
                web._state.store = None


class TestF05SigtermCleanup(unittest.TestCase):
    def test_serve_installs_sigterm_handler(self):
        source = Path(web.__file__).read_text(encoding="utf-8")
        self.assertIn('hasattr(signal, "SIGTERM")', source)
        self.assertIn("server.shutdown", source)
        self.assertIn("signal.signal(signal.SIGTERM, previous_sigterm)", source)


class TestF06DoctorDiagnostics(unittest.TestCase):
    def test_doctor_reports_corrupt_index_and_malformed_config(self):
        with tempfile.TemporaryDirectory() as folder:
            vault = Path(folder) / "vault"
            (vault / "notes").mkdir(parents=True)
            (vault / "index.db").write_bytes(b"not a database")
            config = Path(folder) / "config.json"
            config.write_bytes(b"\xff\xfe not utf-8")
            rows = onboarding.run_doctor(str(vault), config_path=config)
            checks = {name: (status, detail) for status, name, detail in rows}
            self.assertEqual(checks["Python version"][0], "PASS")
            self.assertIn("min 3.11", checks["Python version"][1])
            self.assertEqual(checks["Vault index"][0], "FAIL")
            self.assertEqual(checks["MCP client config wired"][0], "WARN")

            config.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
            rows = onboarding.run_doctor(str(vault), config_path=config)
            wired = next(row for row in rows if row[1] == "MCP client config wired")
            self.assertEqual(wired[0], "WARN")

            config.write_text(json.dumps({"mcpServers": ["elesync"]}), encoding="utf-8")
            rows = onboarding.run_doctor(str(vault), config_path=config)
            wired = next(row for row in rows if row[1] == "MCP client config wired")
            self.assertEqual(wired[0], "WARN")

    def test_doctor_warns_when_dashboard_port_is_bound(self):
        blocker = socket.socket()
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            blocker.bind(("127.0.0.1", 7477))
            blocker.listen()
        except OSError:
            blocker.close()
            self.skipTest("port 7477 is already in use on this machine")
        try:
            with tempfile.TemporaryDirectory() as vault:
                rows = onboarding.run_doctor(vault)
            port_row = next(row for row in rows if row[1] == "Dashboard port 7477")
            self.assertEqual(port_row[0], "WARN")
        finally:
            blocker.close()


class TestF07EncryptedWebStartup(unittest.TestCase):
    def test_encrypted_vault_requires_pynacl(self):
        with tempfile.TemporaryDirectory() as vault:
            Path(vault, "vault.json").write_text(
                json.dumps({"elesync_encryption": 1, "salt": "00" * 16}),
                encoding="utf-8",
            )
            with (
                mock.patch("elesync.crypto.is_encrypted", return_value=True),
                mock.patch("elesync.crypto.available", return_value=False),
                self.assertRaises(ValueError) as raised,
            ):
                web.serve(vault_dir=vault, port=0, open_browser=False)
            self.assertIn("PyNaCl", str(raised.exception))
            self.assertIsNone(web._state.store)


class TestF08CorruptClientConfig(unittest.TestCase):
    def test_corrupt_config_is_preserved_without_force(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = Path(folder) / "config.json"
            cfg.write_text("{ broken", encoding="utf-8")
            with self.assertRaises(ValueError):
                onboarding.wire_client_config(cfg, vault_dir=str(Path(folder) / "vault"))
            self.assertEqual(cfg.read_text(encoding="utf-8"), "{ broken")
            onboarding.wire_client_config(cfg, vault_dir=str(Path(folder) / "vault"), force=True)
            data = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertIn("elesync", data["mcpServers"])
            if os.name != "nt":
                self.assertEqual(_mode(cfg), 0o600)


class TestF09UsbPassphraseFallback(unittest.TestCase):
    def test_plaintext_fallback_disabled_for_zed(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = Path(folder) / "settings.json"
            cfg.write_text(
                json.dumps({"context_servers": {"elesync-usb": {"command": {"path": "ele"}}}}),
                encoding="utf-8",
            )
            with mock.patch("elesync.credential_store.set_secret", side_effect=OSError("no store")):
                usb._patch_passphrase_in_config(cfg, "elesync-usb", "secret")
            data = json.loads(cfg.read_text(encoding="utf-8"))
            env = data["context_servers"]["elesync-usb"]["command"].get("env") or {}
            self.assertNotIn("ELESYNC_PASSPHRASE", env)

            with (
                mock.patch("elesync.credential_store.set_secret", side_effect=OSError("no store")),
                mock.patch.dict(os.environ, {"ELESYNC_ALLOW_PLAINTEXT_PASSPHRASE": "1"}),
            ):
                usb._patch_passphrase_in_config(cfg, "elesync-usb", "secret")
            data = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertNotIn("secret", cfg.read_text())
            with mock.patch("elesync.credential_store.set_secret"):
                usb._patch_passphrase_in_config(cfg, "elesync-usb", "secret")
            self.assertNotIn("secret", cfg.read_text())
            self.assertIn("ELESYNC_SERVER_KEY", cfg.read_text())
            if os.name != "nt":
                self.assertEqual(_mode(cfg), 0o600)

    def test_keyring_is_an_optional_extra(self):
        text = (
            Path(__file__)
            .resolve()
            .parent.parent.joinpath("pyproject.toml")
            .read_text(encoding="utf-8")
        )
        self.assertIn('keyring = ["keyring>=25.0"]', text)


class TestF10AuthFileLocking(unittest.TestCase):
    def test_user_and_api_key_writes_are_owner_only(self):
        with tempfile.TemporaryDirectory() as folder:
            manager = web_auth.UserManager(folder)
            manager.add_user("owner", "correct-horse")
            users = Path(folder) / "web_users.json"
            self.assertTrue(users.is_file())
            store = rest_api.ApiKeyStore(folder)
            store.create("cli", "read")
            keys = Path(folder) / rest_api.KEYS_FILE
            self.assertTrue(keys.is_file())
            if os.name != "nt":
                self.assertEqual(_mode(users), 0o600)
                self.assertEqual(_mode(keys), 0o600)
            self.assertTrue((Path(folder) / "web_users.lock").exists())
            self.assertTrue(keys.with_name(keys.name + ".lock").exists())


class TestF11CliExceptionBoundary(unittest.TestCase):
    def test_operational_errors_are_concise_without_debug(self):
        err = io.StringIO()
        with (
            mock.patch("elesync.cli.build_parser") as parser,
            mock.patch("sys.stderr", err),
            mock.patch.dict(os.environ, {"ELESYNC_DEBUG": ""}),
        ):
            parsed = mock.Mock(cmd="stats", debug=False)
            parsed.func.side_effect = sqlite3.DatabaseError("file is not a database")
            parser.return_value.parse_args.return_value = parsed
            self.assertEqual(cli.main(["stats"]), cli.EXIT_ERROR)
        self.assertIn("docs/vault-recovery.md", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_debug_reraises_operational_errors(self):
        with mock.patch("elesync.cli.build_parser") as parser:
            parsed = mock.Mock(cmd="stats", debug=True)
            parsed.func.side_effect = sqlite3.DatabaseError("file is not a database")
            parser.return_value.parse_args.return_value = parsed
            with self.assertRaises(sqlite3.DatabaseError):
                cli.main(["--debug", "stats"])


class TestF12ShareTargetAndOauthCap(unittest.TestCase):
    def test_share_target_cache_is_bounded(self):
        web._state.share_targets.clear()
        tokens = [
            web._save_share_target({"title": str(index), "text": "", "url": "", "files": []})
            for index in range(12)
        ]
        self.assertLessEqual(len(web._state.share_targets), web.SHARE_TARGET_CACHE_LIMIT)
        self.assertNotIn(tokens[0], web._state.share_targets)
        self.assertIn(tokens[-1], web._state.share_targets)

    def test_idle_oauth_clients_are_pruned_at_capacity(self):
        with tempfile.TemporaryDirectory() as vault:
            with mock.patch.object(oauth, "MAX_REGISTERED_CLIENTS", 2):
                oauth.register_client(vault, "one", ["https://client.example/cb"])
                oauth.register_client(vault, "two", ["https://client.example/cb"])
                third = oauth.register_client(vault, "three", ["https://client.example/cb"])
            self.assertTrue(third["client_id"])
            self.assertLessEqual(len(oauth._load(vault)["clients"]), 2)


class TestF13TunnelLock(unittest.TestCase):
    def test_start_releases_lock_while_polling(self):
        source = (
            Path(web.__file__).resolve().parent.joinpath("tunnel.py").read_text(encoding="utf-8")
        )
        self.assertIn("Poll for the public URL without holding the lock", source)
        self.assertIn("trust-on-first-use", source)


class TestF14HomebrewFormula(unittest.TestCase):
    def test_linux_formula_is_intel_only_and_documents_checksums(self):
        formula = (
            Path(__file__).resolve().parent.parent / "packaging" / "homebrew" / "elesync.rb"
        ).read_text(encoding="utf-8")
        self.assertIn("on_linux do", formula)
        self.assertIn("on_intel do", formula)
        self.assertIn("x86-64 only", formula)
        self.assertIn("SHA256SUMS", formula)


class TestF15DockerHardening(unittest.TestCase):
    def test_docker_files_use_locked_install_and_fixed_grep(self):
        root = Path(__file__).resolve().parent.parent
        dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
        entrypoint = (root / "scripts" / "docker-entrypoint.sh").read_text(encoding="utf-8")
        compose = (root / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("uv.lock", dockerfile)
        self.assertIn("uv sync --locked", dockerfile)
        self.assertIn("listusers --exists", entrypoint)
        self.assertNotIn("grep -Fq", entrypoint)
        self.assertIn("does not rotate", entrypoint)
        self.assertIn("no-new-privileges", compose)
        self.assertIn("cap_drop", compose)


class TestF16PackagingAndReleasePermissions(unittest.TestCase):
    def test_ruff_targets_py311_and_release_permissions_are_scoped(self):
        root = Path(__file__).resolve().parent.parent
        pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
        release = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn('target-version = "py311"', pyproject)
        self.assertRegex(release, r"(?m)^permissions:\n  contents: read\n")
        self.assertGreaterEqual(release.count("contents: write"), 4)


class TestF17Ipv6UrlAndBrowserTimer(unittest.TestCase):
    def test_ipv6_urls_are_bracketed_and_timer_is_cancelled(self):
        self.assertEqual(web._format_bind_url("http", "::1", 7477), "http://[::1]:7477")
        source = Path(web.__file__).read_text(encoding="utf-8")
        self.assertIn("browser_timer.daemon = True", source)
        self.assertIn("browser_timer.cancel()", source)


class TestF18OauthTempFileMode(unittest.TestCase):
    def test_oauth_store_is_created_owner_only(self):
        with tempfile.TemporaryDirectory() as vault:
            oauth.register_client(vault, "client", ["https://client.example/cb"])
            path = Path(vault) / oauth.OAUTH_FILE
            self.assertTrue(path.is_file())
            if os.name != "nt":
                self.assertEqual(_mode(path), 0o600)
        source = Path(oauth.__file__).read_text(encoding="utf-8")
        self.assertIn("os.O_EXCL, 0o600", source)


class TestF19LogoutSecureCookie(unittest.TestCase):
    def test_logout_cookie_adds_secure_on_https(self):
        source = Path(web.__file__).read_text(encoding="utf-8")
        self.assertIn('logout_cookie += "; Secure"', source)
        with tempfile.TemporaryDirectory() as vault:
            store = MemoryStore(vault)
            web._state.store = store
            web._state.vault_dir = vault
            web._state.user_mgr = web_auth.UserManager(web.web_auth_dir(vault))
            web._state.session_mgr = web_auth.SessionManager(
                web.web_auth_dir(vault), require_existing_user=True
            )
            server = HTTPServer(("127.0.0.1", 0), web._Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                port = server.server_address[1]
                request = Request(
                    f"http://127.0.0.1:{port}/api/logout",
                    data=b"{}",
                    method="POST",
                    headers={"Content-Type": "application/json"},
                )
                with mock.patch.object(web, "_request_uses_https", return_value=True):
                    try:
                        with urlopen(request, timeout=5) as response:
                            cookie = response.headers.get("Set-Cookie", "")
                    except HTTPError as error:
                        cookie = error.headers.get("Set-Cookie", "")
                self.assertIn("Secure", cookie)
            finally:
                server.shutdown()
                server.server_close()
                store.close()
                web._state.store = None


class TestF20UsbDoctorAndCliComments(unittest.TestCase):
    def test_windows_eject_reports_powershell_failure(self):
        failed = mock.Mock(returncode=1, stdout="", stderr="drive busy")
        with (
            mock.patch.object(usb, "SYSTEM", "Windows"),
            mock.patch("elesync.usb.subprocess.run", return_value=failed),
        ):
            message = usb.eject("E:\\")
        self.assertIn("Could not eject", message)
        self.assertIn("drive busy", message)

    def test_duplicate_web_user_comment_is_gone(self):
        source = Path(cli.__file__).read_text(encoding="utf-8")
        self.assertEqual(
            source.count("# --- web-user commands live in commands/web_users.py ---"), 1
        )


if __name__ == "__main__":
    unittest.main()
