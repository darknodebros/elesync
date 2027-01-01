"""Regression tests for Bearer-token auth on the HTTP/SSE MCP transport.

These exist because the middleware was previously *configured* but never
actually attached to the served Starlette app (build_server tried to reach
it through `mcp.app` / `mcp._app`, neither of which FastMCP ever sets) --
so ELESYNC_TOKEN silently protected nothing. See CHANGELOG [1.9.1].

The assertions here don't try to speak full MCP JSON-RPC; they only need to
prove the middleware itself is on the request path: an unauthenticated
request must never reach routing (always 401, even for a path that doesn't
exist), and a correctly authenticated request must be let through past the
middleware (i.e. must NOT be 401 -- what happens after that is routing's
job, not auth's).
"""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

try:
    from starlette.testclient import TestClient

    STARLETTE_AVAILABLE = True
except ImportError:  # pragma: no cover
    STARLETTE_AVAILABLE = False

try:
    import mcp as _mcp_pkg  # noqa: F401

    MCP_AVAILABLE = True
except ImportError:  # pragma: no cover
    MCP_AVAILABLE = False


_DEFAULT_TOKEN = object()  # sentinel: "use self.token" vs. explicitly-passed None


@unittest.skipUnless(STARLETTE_AVAILABLE and MCP_AVAILABLE, "mcp SDK not installed")
class TestBearerAuthEnforced(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault_dir = self._tmp.name
        self.token = "s3cr3t-test-token"
        self._built_stores = []
        from elesync.project_service import ProjectService
        from elesync.store import MemoryStore
        from tests.owner_fixture import owner_vault

        self.key = owner_vault(self, self.vault_dir)
        with MemoryStore(self.vault_dir, key=self.key) as store:
            projects = ProjectService(store)
            self.project_id = projects.create("Synthetic")["id"]
            projects.set_access(self.project_id, "claude", True, False, False)
        env = patch.dict(
            os.environ,
            {"ELESYNC_PROJECT_ID": self.project_id, "ELESYNC_PROJECT_PROVIDER": "claude"},
        )
        env.start()
        self.addCleanup(env.stop)

    def tearDown(self):
        # Close every store this test built *before* cleaning up the temp
        # directory. On POSIX this is harmless either way (you can unlink a
        # file while a handle to it is still open), but on Windows an open
        # SQLite connection blocks deletion outright: PermissionError:
        # [WinError 32] "The process cannot access the file because it is
        # being used by another process" on index.db. Closing explicitly
        # here makes this test suite behave identically on both platforms
        # instead of "happening to work" on POSIX by accident.
        for store in self._built_stores:
            store.close()
        self._tmp.cleanup()

    def _build(self, auth_token=_DEFAULT_TOKEN):
        from elesync.mcp_server import build_server

        token = self.token if auth_token is _DEFAULT_TOKEN else auth_token
        mcp = build_server(vault_dir=self.vault_dir, auth_token=token, owner_key=self.key)
        self._built_stores.append(mcp.elesync_store)
        return mcp

    def test_revocation_and_rotation_apply_without_restart(self):
        config = {"http": {"auth": {"token": "first"}}}
        with (
            patch.dict(os.environ, {}, clear=False) as env,
            patch("elesync.cli._load_config", side_effect=lambda: config),
        ):
            env.pop("ELESYNC_TOKEN", None)
            mcp = self._build(auth_token=None)
            client = TestClient(mcp.streamable_http_app(), raise_server_exceptions=False)

            def check(token):
                return client.get(
                    "/missing", headers={"Authorization": "Bearer " + token}
                ).status_code

            self.assertEqual(check("first"), 404)
            config["http"]["auth"]["token"] = "second"
            self.assertEqual(check("first"), 401)
            self.assertEqual(check("second"), 404)
            config["http"]["auth"].pop("token")
            self.assertEqual(check("second"), 401)
            self.assertEqual(check("first"), 401)

    def test_streamable_http_rejects_missing_auth(self):
        mcp = self._build()
        app = mcp.streamable_http_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/definitely-not-a-real-path")
        self.assertEqual(resp.status_code, 401, resp.text)

    def test_oauth_resource_requires_auth_before_any_token_exists(self):
        with (
            patch.dict(
                os.environ, {"ELESYNC_MCP_RESOURCE": "https://server.example/mcp"}, clear=True
            ),
            patch("elesync.cli._load_config", return_value={}),
        ):
            server = self._build(auth_token=None)
            client = TestClient(server.streamable_http_app(), raise_server_exceptions=False)
            response = client.get("/missing")
            self.assertEqual(response.status_code, 401)
            self.assertIn("resource_metadata=", response.headers["www-authenticate"])

    def test_streamable_http_rejects_wrong_token(self):
        mcp = self._build()
        app = mcp.streamable_http_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get(
            "/definitely-not-a-real-path",
            headers={"Authorization": "Bearer wrong-token"},
        )
        self.assertEqual(resp.status_code, 401, resp.text)

    def test_streamable_http_allows_correct_token_past_middleware(self):
        mcp = self._build()
        app = mcp.streamable_http_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get(
            "/definitely-not-a-real-path",
            headers={"Authorization": f"Bearer {self.token}"},
        )
        # Middleware must let it through -- routing then 404s on the bogus
        # path, which is fine; a 401 here would mean auth is still broken.
        self.assertEqual(resp.status_code, 404, resp.text)

    def test_sse_app_also_enforces_auth(self):
        # The bug affected both streamable_http_app() and sse_app() --
        # regression-guard both transports, not just the default one.
        mcp = self._build()
        app = mcp.sse_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/definitely-not-a-real-path")
        self.assertEqual(resp.status_code, 401, resp.text)

    def test_unscoped_bearer_is_denied(self):
        os.environ.pop("ELESYNC_PROJECT_ID")
        server = self._build()
        for app in (server.streamable_http_app(), server.sse_app()):
            client = TestClient(app)
            self.assertEqual(
                client.get("/mcp", headers={"Authorization": "Bearer " + self.token}).status_code,
                403,
            )

    def test_no_token_configured_denies_even_after_restart(self):
        with (
            patch.dict(os.environ, {}, clear=False) as env,
            patch("elesync.cli._load_config", return_value={}),
        ):
            env.pop("ELESYNC_TOKEN", None)
            env.pop("ELESYNC_MCP_RESOURCE", None)
            for _ in range(2):
                mcp = self._build(auth_token=None)
                for app in (mcp.streamable_http_app(), mcp.sse_app()):
                    client = TestClient(app)
                    for headers in ({}, {"Authorization": "Bearer revoked"}):
                        self.assertEqual(client.get("/mcp", headers=headers).status_code, 401)
                self._built_stores.pop().close()

    def test_a_configured_token_gates_even_without_an_explicit_argument(self):
        """The resolution path itself: config token -> middleware active.

        Complements the test above -- together they prove build_server honours
        a resolved token rather than only an explicitly passed one.
        """
        with (
            patch.dict(os.environ, {}, clear=False) as env,
            patch(
                "elesync.cli._load_config",
                return_value={"http": {"auth": {"token": "from-config"}}},
            ),
        ):
            env.pop("ELESYNC_TOKEN", None)
            mcp = self._build(auth_token=None)
            client = TestClient(mcp.streamable_http_app(), raise_server_exceptions=False)
            self.assertEqual(client.get("/nope").status_code, 401)
            ok = client.get("/nope", headers={"Authorization": "Bearer from-config"})
            self.assertEqual(ok.status_code, 404, ok.text)


if __name__ == "__main__":
    unittest.main()
