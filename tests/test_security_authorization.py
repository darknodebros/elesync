"""Security regressions at command, HTTP approval, and MCP boundaries."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import multiprocessing
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from elesync import cli, mcp_server, oauth
from elesync.project_service import ProjectService
from elesync.store import MemoryStore
from tests._env import home_only_env
from tests.test_web_auth_integration import AuthEnabledWebServerTestCase


def _concurrent_project_save(vault, project_id, barrier, results, key=None):
    from elesync.service import MemoryService

    try:
        with MemoryStore(vault, key=key) as store:
            client = MemoryService(
                store, project_id=project_id, project_read=True, project_write=True
            )
            barrier.wait(timeout=15)
            results.put(("ok", client.remember("Concurrent synthetic note", type="fact")))
    except Exception as exc:
        results.put(("error", repr(exc)))


def _interrupted_project_save(vault, project_id, written, resume, key=None):
    from elesync.service import MemoryService

    with MemoryStore(vault, key=key) as store:
        original = store._write_note

        def stop_after_note(item):
            original(item)
            written.set()
            if not resume.wait(20):
                raise TimeoutError("test parent did not resume writer")

        with mock.patch.object(store, "_write_note", side_effect=stop_after_note):
            MemoryService(store, project_id=project_id).remember(
                "Interrupted synthetic note", type="fact"
            )


class TestStandaloneExposureGuard(unittest.TestCase):
    def test_standalone_command_refuses_public_http_and_sse_without_auth(self):
        for transport in ("http", "sse"):
            for exposure in (["--host", "0.0.0.0"], ["--allowed-host", "public.example"]):
                with (
                    self.subTest(transport=transport, exposure=exposure),
                    mock.patch.dict(os.environ, home_only_env(), clear=True),
                    mock.patch.object(cli, "_load_config", return_value={}),
                    mock.patch.object(mcp_server, "build_server") as build,
                    mock.patch("sys.argv", ["elesync", "--transport", transport, *exposure]),
                    redirect_stderr(io.StringIO()),
                    self.assertRaises(SystemExit) as stopped,
                ):
                    mcp_server.main()
                self.assertEqual(stopped.exception.code, 2)
                build.assert_not_called()

    def test_environment_tunnel_hostname_is_also_guarded(self):
        with (
            mock.patch.dict(
                os.environ,
                home_only_env(
                    {"ELESYNC_TRANSPORT": "http", "ELESYNC_ALLOWED_HOSTS": "public.example"}
                ),
                clear=True,
            ),
            mock.patch.object(cli, "_load_config", return_value={}),
            mock.patch.object(mcp_server, "build_server") as build,
            mock.patch("sys.argv", ["elesync"]),
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as stopped,
        ):
            mcp_server.main()
        self.assertEqual(stopped.exception.code, 2)
        build.assert_not_called()

    def test_authenticated_network_and_private_transports_still_start(self):
        scoped = {
            "ELESYNC_TOKEN": "test",
            "ELESYNC_PROJECT_ID": "project",
            "ELESYNC_PROJECT_PROVIDER": "claude",
        }
        cases = [
            (["--transport", "http", "--allowed-host", "public.example"], scoped),
            (["--transport", "sse", "--allowed-host", "public.example"], scoped),
            (["--transport", "http"], scoped),
            (["--transport", "stdio"], {}),
        ]
        for args, env in cases:
            with (
                self.subTest(args=args),
                mock.patch.dict(os.environ, home_only_env(env), clear=True),
                mock.patch.object(cli, "_load_config", return_value={}),
                mock.patch.object(mcp_server, "build_server") as build,
                mock.patch("sys.argv", ["elesync", *args]),
                redirect_stdout(io.StringIO()),
            ):
                mcp_server.main()
            build.return_value.run.assert_called_once()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class TestOAuthApprovalRoles(AuthEnabledWebServerTestCase):
    def setUp(self):
        from elesync import web

        env = mock.patch.dict(os.environ, {"ELESYNC_MCP_RESOURCE": "https://server.example/mcp"})
        env.start()
        self.addCleanup(env.stop)
        self.project = ProjectService(web._state.store).create("OAuth role regression")
        web._state.store.set_project_access(self.project["id"], "chatgpt", True, True, True)
        self.client = oauth.register_client(
            web._state.vault_dir, "Audit client", ["https://client.example/callback"]
        )
        self.verifier = "regression-verifier-with-enough-entropy".ljust(43, "x")
        self.fields = {
            "client_id": self.client["client_id"],
            "redirect_uri": "https://client.example/callback",
            "response_type": "code",
            "code_challenge_method": "S256",
            "code_challenge": oauth._pkce_challenge(self.verifier),
            "project_id": self.project["id"],
            "provider": "chatgpt",
        }

    def _request(self, username, method, *, valid_csrf=True):
        from elesync import web

        token = web._state.session_mgr.create_session(username)
        fields = {**self.fields, "csrf_token": web._csrf_token_for(token) if valid_csrf else "bad"}
        url = f"http://127.0.0.1:{self.port}/oauth/authorize"
        body = None
        if method == "POST":
            initial = Request(
                url + "?" + urlencode(self.fields),
                headers={"Cookie": f"{web.SESSION_COOKIE_NAME}={token}"},
            )
            try:
                with build_opener(_NoRedirect).open(initial, timeout=5) as response:
                    html = response.read().decode()
                import re

                transaction = re.search(r'name="transaction" value="([^"]+)"', html).group(1)
            except HTTPError:
                transaction = ""
            fields = {
                "transaction": transaction,
                "choice": self.project["id"] + ":chatgpt",
                "csrf_token": web._csrf_token_for(token) if valid_csrf else "bad",
            }
            body = urlencode(fields).encode()
        if method == "GET":
            url += "?" + urlencode(fields)
        request = Request(
            url,
            data=body,
            method=method,
            headers={
                "Cookie": f"{web.SESSION_COOKIE_NAME}={token}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        try:
            response = build_opener(_NoRedirect).open(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.code, response.headers, response.read()

    def test_viewer_cannot_view_or_submit_approval_even_with_valid_csrf(self):
        from elesync import web

        before = oauth._load(web._state.vault_dir)
        for method in ("GET", "POST"):
            with self.subTest(method=method):
                status, _, _ = self._request(self.VIEWER_USER, method)
                self.assertEqual(status, 403)
        self.assertEqual(oauth._load(web._state.vault_dir), before)

    def test_guest_cannot_approve_existing_write_grant(self):
        from elesync import web

        web._state.user_mgr.add_user("guest", "guestpass123", guest=True)
        self.assertEqual(self._request("guest", "POST")[0], 403)

    def test_admin_approval_still_requires_csrf_and_issues_project_token(self):
        from elesync import web

        status, headers, _ = self._request(self.ADMIN_USER, "GET")
        self.assertEqual(status, 200)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(self._request(self.ADMIN_USER, "POST", valid_csrf=False)[0], 403)
        status, headers, _ = self._request(self.ADMIN_USER, "POST")
        self.assertEqual(status, 302)
        code = parse_qs(urlparse(headers["Location"]).query)["code"][0]
        issued = oauth.exchange_code(
            web._state.vault_dir,
            code,
            self.client["client_id"],
            self.fields["redirect_uri"],
            self.verifier,
        )
        access = oauth.validate_token(web._state.vault_dir, issued["access_token"])
        self.assertEqual(access["project_id"], self.project["id"])
        self.assertTrue(access["permissions"]["can_write"])

    def test_generic_oauth_request_selects_project_and_transaction_is_single_use(self):
        import re

        from elesync import web

        fields = {k: v for k, v in self.fields.items() if k not in ("project_id", "provider")}
        token = web._state.session_mgr.create_session(self.ADMIN_USER)
        url = f"http://127.0.0.1:{self.port}/oauth/authorize"
        headers = {"Cookie": f"{web.SESSION_COOKIE_NAME}={token}"}
        with build_opener(_NoRedirect).open(
            Request(url + "?" + urlencode(fields), headers=headers)
        ) as response:
            html = response.read().decode()
        self.assertIn(self.project["name"], html)
        transaction = re.search(r'name="transaction" value="([^"]+)"', html).group(1)
        data = urlencode(
            {
                "transaction": transaction,
                "choice": self.project["id"] + ":chatgpt",
                "csrf_token": web._csrf_token_for(token),
            }
        ).encode()
        request = Request(
            url, data=data, headers={**headers, "Content-Type": "application/x-www-form-urlencoded"}
        )
        with self.assertRaises(HTTPError) as approved:
            build_opener(_NoRedirect).open(request)
        self.assertEqual(approved.exception.code, 302)
        code = parse_qs(urlparse(approved.exception.headers["Location"]).query)["code"][0]
        approved.exception.close()
        issued = oauth.exchange_code(
            web._state.vault_dir,
            code,
            self.client["client_id"],
            self.fields["redirect_uri"],
            self.verifier,
            expected_resource="https://server.example/mcp",
        )
        access = oauth.validate_token(
            web._state.vault_dir, issued["access_token"], "https://server.example/mcp"
        )
        self.assertEqual(access["project_id"], self.project["id"])
        self.assertEqual(access["provider"], "chatgpt")
        with self.assertRaises(HTTPError) as reused:
            build_opener(_NoRedirect).open(request)
        self.assertEqual(reused.exception.code, 400)
        reused.exception.close()

    def test_oauth_transaction_rejects_cross_session_and_unlisted_project(self):
        import re

        from elesync import web

        url = f"http://127.0.0.1:{self.port}/oauth/authorize"
        session_a = web._state.session_mgr.create_session(self.ADMIN_USER)
        session_b = web._state.session_mgr.create_session(self.ADMIN_USER)
        headers_a = {"Cookie": f"{web.SESSION_COOKIE_NAME}={session_a}"}

        def transaction():
            with build_opener(_NoRedirect).open(
                Request(url + "?" + urlencode(self.fields), headers=headers_a)
            ) as response:
                return re.search(
                    r'name="transaction" value="([^"]+)"', response.read().decode()
                ).group(1)

        for token, choice in (
            (session_b, self.project["id"] + ":chatgpt"),
            (session_a, "0" * 32 + ":chatgpt"),
        ):
            data = urlencode(
                {
                    "transaction": transaction(),
                    "choice": choice,
                    "csrf_token": web._csrf_token_for(token),
                }
            ).encode()
            request = Request(
                url,
                data=data,
                headers={
                    "Cookie": f"{web.SESSION_COOKIE_NAME}={token}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
            with self.assertRaises(HTTPError) as rejected:
                build_opener(_NoRedirect).open(request)
            self.assertEqual(rejected.exception.code, 400)
            rejected.exception.close()

    def test_consent_rejects_permission_changes_before_approval(self):
        import re

        from elesync import web

        url = f"http://127.0.0.1:{self.port}/oauth/authorize"
        session = web._state.session_mgr.create_session(self.ADMIN_USER)
        headers = {"Cookie": f"{web.SESSION_COOKIE_NAME}={session}"}
        for before, after in ((False, True), (True, False)):
            web._state.store.set_project_access(self.project["id"], "chatgpt", True, before, False)
            with build_opener(_NoRedirect).open(
                Request(url + "?" + urlencode(self.fields), headers=headers)
            ) as response:
                html = response.read().decode()
            tx = re.search(r'name="transaction" value="([^"]+)"', html).group(1)
            web._state.store.set_project_access(self.project["id"], "chatgpt", True, after, False)
            body = urlencode(
                {
                    "transaction": tx,
                    "choice": self.project["id"] + ":chatgpt",
                    "csrf_token": web._csrf_token_for(session),
                }
            ).encode()
            request = Request(
                url,
                data=body,
                headers={**headers, "Content-Type": "application/x-www-form-urlencoded"},
            )
            with self.assertRaises(HTTPError) as rejected:
                build_opener(_NoRedirect).open(request)
            self.assertEqual(rejected.exception.code, 400)
            rejected.exception.close()


class TestOAuthGrantReductions(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"ELESYNC_MCP_RESOURCE": "https://server.example/mcp"})
        env.start()
        self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.vault = Path(self.temp.name)
        self._seed_vault()

    def _seed_vault(self, key=None):
        self.store = MemoryStore(self.vault, key=key)
        self.addCleanup(self.store.close)
        self.projects = ProjectService(self.store)
        self.project = self.projects.create("Scoped project")
        self.other = self.projects.create("Other project")
        self.projects.set_access(self.project["id"], "chatgpt", True, True, True)
        self.client = oauth.register_client(self.vault, "Client", ["https://client.example/cb"])
        self.verifier = "grant-reduction-verifier".ljust(43, "x")
        self.pending = self._code()
        self.issued = self._exchange(self._code())

    def _code(self, *, project=None, provider="chatgpt", can_write=True):
        challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest())
        return oauth.create_code(
            self.vault,
            self.client["client_id"],
            "https://client.example/cb",
            challenge.rstrip(b"=").decode(),
            project or self.project["id"],
            {"can_read": True, "can_write": can_write, "can_read_conversations": True},
            provider=provider,
            resource="https://server.example/mcp",
        )

    def _exchange(self, code):
        return oauth.exchange_code(
            self.vault, code, self.client["client_id"], "https://client.example/cb", self.verifier
        )

    def _permissions(self, issued):
        return oauth.validate_token(self.vault, issued["access_token"])["permissions"]

    def test_project_resources_never_disclose_other_project_memories(self):
        from elesync.models import MemoryItem
        from elesync.service import MemoryService

        outside = MemoryItem(
            content="The secret mascot is a purple walrus", type="fact", scopes=["privateb"]
        )
        self.store.upsert(outside)
        self.store.add_to_project(self.other["id"], outside.id)
        readonly = MemoryService(
            self.store, project_id=self.project["id"], project_read=True, project_write=False
        )
        for result in (
            readonly.recent(),
            readonly.conflicts(),
            readonly.scope_summary(),
            readonly.audit_summary(),
            readonly.templates(),
        ):
            self.assertNotIn("purple walrus", result)
            self.assertNotIn("privateb", result)
        writeonly = MemoryService(
            self.store, project_id=self.project["id"], project_read=False, project_write=True
        )
        for result in (
            writeonly.recent(),
            writeonly.conflicts(),
            writeonly.scope_summary(),
            writeonly.status(),
        ):
            self.assertIn("does not have read access", result)
            self.assertNotIn("purple walrus", result)
        self.assertNotIn(outside.id[:8], writeonly.remember(outside.content, type="fact"))
        inside = MemoryItem(content="An old synthetic note", type="fact")
        self.store.upsert(inside)
        self.store.add_to_project(self.project["id"], inside.id)
        self.store.supersede(inside.id, outside.id, "2026-01-01T00:00:00Z")
        self.assertNotIn(outside.id, readonly.recent())
        self.assertNotIn("An old synthetic note", readonly.recent())

    def test_project_write_cannot_mutate_shared_vault_memories(self):
        from elesync.models import MemoryItem
        from elesync.service import MemoryService

        shared = MemoryItem(content="Shared synthetic memory", type="fact")
        self.store.upsert(shared)
        self.store.add_to_project(self.project["id"], shared.id)
        self.store.add_to_project(self.other["id"], shared.id)
        client = MemoryService(
            self.store, project_id=self.project["id"], project_read=True, project_write=True
        )
        for result in (
            client.forget(shared.id),
            client.scope(shared.id, "private"),
            client.supersede(shared.id, shared.id),
            client.link_memories(shared.id, shared.id),
            client.resolve_conflict("anything"),
        ):
            self.assertIn("unavailable for project-scoped", result)
        self.assertIsNotNone(self.store.get(shared.id))
        self.assertEqual(self.store.get(shared.id).scopes, [])
        self.assertTrue(
            any(item.id == shared.id for item in self.store.project_memories(self.other["id"]))
        )

    def test_project_remember_does_not_deduplicate_across_projects(self):
        from elesync.service import MemoryService

        a = MemoryService(
            self.store, project_id=self.project["id"], project_read=True, project_write=True
        )
        b = MemoryService(
            self.store, project_id=self.other["id"], project_read=True, project_write=True
        )
        self.assertIn("Saved", b.remember("Same synthetic content", type="fact"))
        b_id = self.store.project_memories(self.other["id"])[0].id
        response = a.remember("Same synthetic content", type="fact")
        self.assertIn("Saved", response)
        self.assertNotIn(b_id[:8], response)
        a_items = self.store.project_memories(self.project["id"])
        self.assertEqual(len(a_items), 1)
        self.assertNotEqual(a_items[0].id, b_id)
        self.assertIn("Already in your project", a.remember("Same synthetic content", type="fact"))

    def test_deduplication_does_not_disclose_a_hidden_project_memory(self):
        from elesync.models import MemoryItem
        from elesync.service import MemoryService

        hidden = MemoryItem(
            content="Synthetic hidden note", source="ai", type="fact", scopes=["private"]
        )
        self.store.upsert(hidden)
        self.store.add_to_project(self.project["id"], hidden.id)
        client = MemoryService(self.store, grant={"public"}, project_id=self.project["id"])
        existing = client.remember(hidden.content, type="fact")
        new = client.remember("Synthetic new note", type="fact")
        self.assertEqual(existing, new)
        self.assertNotIn(hidden.id[:8], existing)

    def test_project_save_after_removal_deduplicates_retries(self):
        from elesync.service import MemoryService

        client = MemoryService(
            self.store, project_id=self.project["id"], project_read=True, project_write=True
        )
        client.remember("Synthetic removal case", type="fact")
        item = self.store.project_memories(self.project["id"])[0]
        self.store.remove_from_project(self.project["id"], item.id)
        client.remember("Synthetic removal case", type="fact")
        client.remember("Synthetic removal case", type="fact")
        self.assertEqual(len(self.store.project_memories(self.project["id"])), 1)

    def test_project_save_deduplicates_after_owner_edit(self):
        from elesync.service import MemoryService

        client = MemoryService(
            self.store, project_id=self.project["id"], project_read=True, project_write=True
        )
        client.remember("Original synthetic content", type="fact")
        item = self.store.project_memories(self.project["id"])[0]
        item.content = "Edited synthetic content"
        item.content_hash = item.compute_hash()
        self.store.update(item)
        client.remember(item.content, type="fact")
        self.assertEqual(len(self.store.project_memories(self.project["id"])), 1)

    def test_failed_project_association_leaves_no_unassigned_note(self):
        from elesync.service import MemoryService

        client = MemoryService(
            self.store, project_id=self.project["id"], project_read=True, project_write=True
        )
        with mock.patch.object(
            self.store, "add_to_project", side_effect=OSError("synthetic failure")
        ):
            with self.assertRaises(OSError):
                client.remember("Synthetic failed association", type="fact")
        self.assertFalse(any(i.content == "Synthetic failed association" for i in self.store.all()))

    def test_concurrent_process_project_saves_are_idempotent(self):
        ctx = multiprocessing.get_context("spawn")
        barrier = ctx.Barrier(2)
        results = ctx.Queue()
        processes = [
            ctx.Process(
                target=_concurrent_project_save,
                args=(str(self.vault), self.project["id"], barrier, results),
            )
            for _ in range(2)
        ]
        for process in processes:
            process.start()
        for process in processes:
            process.join(20)
            if process.is_alive():
                process.terminate()
                process.join()
                self.fail("concurrent save did not complete")
            self.assertEqual(process.exitcode, 0)
        outcomes = [results.get(timeout=5) for _ in processes]
        self.assertTrue(all(result[0] == "ok" for result in outcomes), outcomes)
        items = self.store.project_memories(self.project["id"])
        self.assertEqual(len([i for i in items if i.content == "Concurrent synthetic note"]), 1)

    def test_interrupted_project_save_recovers_without_orphan_or_data_loss(self):
        from elesync.models import MemoryItem

        existing = MemoryItem(content="Existing synthetic note", type="fact")
        self.store.upsert(existing)
        self.store.add_to_project(self.project["id"], existing.id)
        ctx = multiprocessing.get_context("spawn")
        written, resume = ctx.Event(), ctx.Event()
        process = ctx.Process(
            target=_interrupted_project_save,
            args=(str(self.vault), self.project["id"], written, resume),
        )
        process.start()
        try:
            self.assertTrue(written.wait(15), "writer did not reach the interruption point")
        finally:
            process.terminate()
            process.join(10)
        with MemoryStore(self.vault) as reopened:
            reopened.reindex()
            self.assertIsNotNone(reopened.get(existing.id))
            self.assertTrue(
                any(i.id == existing.id for i in reopened.project_memories(self.project["id"]))
            )
            orphaned = [
                i for i in reopened.unfiled_memories() if i.content == "Interrupted synthetic note"
            ]
            self.assertEqual(orphaned, [])

    def test_interrupted_recovery_can_be_repeated_without_losing_existing_data(self):
        from elesync.models import MemoryItem

        existing = MemoryItem(content="Keep existing note", type="fact")
        self.store.upsert(existing)
        self.store.add_to_project(self.project["id"], existing.id)
        pending = MemoryItem(content="Pending synthetic note", type="fact")
        with self.store.project_write_lock():
            self.store._begin_project_write(pending, self.project["id"])
            self.store.upsert_status(pending)
            sync_directory = self.store._sync_directory

            def interrupted(path):
                if path == self.store.notes_dir:
                    raise OSError("synthetic recovery interruption")
                sync_directory(path)

            with mock.patch.object(self.store, "_sync_directory", side_effect=interrupted):
                with self.assertRaises(OSError):
                    self.store._recover_project_write()
        for _ in range(2):
            with MemoryStore(self.vault) as reopened:
                self.assertIsNotNone(reopened.get(existing.id))
                self.assertIsNone(reopened.get(pending.id))
                self.assertTrue(
                    any(i.id == existing.id for i in reopened.project_memories(self.project["id"]))
                )

    def test_recovery_removes_only_transaction_created_events(self):
        from elesync.models import MemoryItem

        item = MemoryItem(content="Event rollback note", type="fact")
        with self.store.project_write_lock():
            self.store._record_project_event_unsafe(
                self.project["id"], "memory_added", "Earlier event", "", subject_id=item.id
            )
            self.store.db.commit()
            self.store._write_projects_manifest_unsafe()
            self.store._begin_project_write(item, self.project["id"])
            self.store.upsert_status(item)
            with mock.patch.object(
                self.store,
                "_write_projects_manifest_unsafe",
                side_effect=OSError("synthetic failure"),
            ):
                with self.assertRaises(OSError):
                    self.store.add_to_project(self.project["id"], item.id)
        with MemoryStore(self.vault) as reopened:
            self.assertIsNone(reopened.get(item.id))
            events = [
                e for e in reopened.project_snapshot()["events"] if e["subject_id"] == item.id
            ]
            self.assertEqual([e["title"] for e in events], ["Earlier event"])
        with MemoryStore(self.vault) as reopened:
            events = [
                e for e in reopened.project_snapshot()["events"] if e["subject_id"] == item.id
            ]
            self.assertEqual([e["title"] for e in events], ["Earlier event"])

    def test_legacy_journal_with_ambiguous_event_preserves_all_data(self):
        from elesync.models import MemoryItem

        item = MemoryItem(content="Legacy interrupted synthetic note", type="fact")
        with self.store.project_write_lock():
            self.store._begin_project_write(item, self.project["id"])
            journal = self.store._project_journal_path()
            payload = json.loads(journal.read_text())
            payload["version"] = 1
            payload.pop("prior_events")
            self.store._atomic_file_write(journal, json.dumps(payload).encode())
            self.store.upsert_status(item)
            self.store._record_project_event_unsafe(
                self.project["id"], "memory_added", "Ambiguous event", "", subject_id=item.id
            )
            self.store.db.commit()
        with MemoryStore(self.vault) as reopened:
            self.assertIsNotNone(reopened.get(item.id))  # reads continue
            with self.assertRaisesRegex(RuntimeError, "ambiguous event"):
                reopened.upsert(MemoryItem(content="Blocked synthetic save", type="fact"))
        self.assertTrue(journal.exists())
        self.assertTrue(self.store._note_path(item.id).exists())
        row = self.store.db.execute(
            "SELECT title FROM project_events WHERE subject_id = ?", (item.id,)
        ).fetchone()
        self.assertEqual(row["title"], "Ambiguous event")

    def test_legacy_journal_with_attached_ambiguous_event_preserves_all_data(self):
        from elesync.models import MemoryItem

        item = MemoryItem(content="Legacy attached synthetic note", type="fact")
        with self.store.project_write_lock():
            self.store._begin_project_write(item, self.project["id"])
            journal = self.store._project_journal_path()
            payload = json.loads(journal.read_text())
            payload["version"] = 1
            payload.pop("prior_events")
            self.store._atomic_file_write(journal, json.dumps(payload).encode())
            self.store.upsert_status(item)
            self.store.add_to_project(self.project["id"], item.id)
        with MemoryStore(self.vault) as reopened:
            self.assertIsNotNone(reopened.get(item.id))  # reads continue
            with self.assertRaisesRegex(RuntimeError, "ambiguous event"):
                reopened.upsert(MemoryItem(content="Blocked synthetic save", type="fact"))
        self.assertTrue(journal.exists())
        self.assertTrue(self.store._note_path(item.id).exists())
        self.assertIsNotNone(
            self.store.db.execute(
                "SELECT 1 FROM project_memories WHERE project_id = ? AND memory_id = ?",
                (self.project["id"], item.id),
            ).fetchone()
        )
        self.assertIsNotNone(
            self.store.db.execute(
                "SELECT 1 FROM project_events WHERE subject_id = ? AND event_type = 'memory_added'",
                (item.id,),
            ).fetchone()
        )

    def test_manifest_replace_failure_keeps_previous_file(self):
        previous = self.store._projects_path().read_bytes()
        order = []
        real_sync, real_replace = os.fsync, os.replace

        def sync(fd):
            order.append("sync")
            return real_sync(fd)

        def replace(source, target):
            order.append("replace")
            return real_replace(source, target)

        with (
            mock.patch("elesync.store.os.fsync", side_effect=sync),
            mock.patch("elesync.store.os.replace", side_effect=replace),
        ):
            self.store._write_projects_manifest_unsafe()
        self.assertIn("sync", order[: order.index("replace")])
        previous = self.store._projects_path().read_bytes()
        with mock.patch("elesync.store.os.replace", side_effect=OSError("synthetic failure")):
            with self.assertRaises(OSError):
                self.store._write_projects_manifest_unsafe()
        self.assertEqual(self.store._projects_path().read_bytes(), previous)

    def test_recovery_keeps_a_committed_project_memory(self):
        from elesync.models import MemoryItem

        item = MemoryItem(content="Committed synthetic note", type="fact")
        with self.store.project_write_lock():
            self.store._begin_project_write(item, self.project["id"])
            self.store.upsert_status(item)
            self.store.add_to_project(self.project["id"], item.id)
            self.store._sync_project_write_files(item.id)
        for _ in range(2):
            with MemoryStore(self.vault) as reopened:
                self.assertIsNotNone(reopened.get(item.id))
                self.assertTrue(
                    any(i.id == item.id for i in reopened.project_memories(self.project["id"]))
                )

    def test_encrypted_vault_concurrent_saves_refresh_project_membership(self):
        from elesync import crypto

        if not crypto.available():
            self.skipTest("PyNaCl not installed")
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            (vault / "vault.json").write_text(json.dumps({"elesync_encryption": 1}))
            key = os.urandom(32)
            with MemoryStore(vault, key=key) as store:
                project = ProjectService(store).create("Encrypted synthetic project")
            ctx = multiprocessing.get_context("spawn")
            barrier, results = ctx.Barrier(2), ctx.Queue()
            processes = [
                ctx.Process(
                    target=_concurrent_project_save,
                    args=(str(vault), project["id"], barrier, results, key),
                )
                for _ in range(2)
            ]
            for process in processes:
                process.start()
            for process in processes:
                process.join(20)
                if process.is_alive():
                    process.terminate()
                    process.join()
                    self.fail("encrypted concurrent save did not complete")
                self.assertEqual(process.exitcode, 0)
            outcomes = [results.get(timeout=5) for _ in processes]
            self.assertTrue(all(result[0] == "ok" for result in outcomes), outcomes)
            with MemoryStore(vault, key=key) as reopened:
                self.assertEqual(len(reopened.project_memories(project["id"])), 1)

            written, resume = ctx.Event(), ctx.Event()
            process = ctx.Process(
                target=_interrupted_project_save,
                args=(str(vault), project["id"], written, resume, key),
            )
            process.start()
            try:
                self.assertTrue(written.wait(15))
                journal = (vault / ".project-write.enc").read_bytes()
                self.assertNotIn(b"Interrupted synthetic note", journal)
            finally:
                process.terminate()
                process.join(10)
            for _ in range(2):
                with MemoryStore(vault, key=key) as reopened:
                    self.assertEqual(len(reopened.project_memories(project["id"])), 1)
                    self.assertFalse(
                        any(i.content == "Interrupted synthetic note" for i in reopened.all())
                    )

    def test_reductions_cover_access_refresh_pending_codes_and_do_not_expand_again(self):
        self.projects.set_access(self.project["id"], "chatgpt", True, False, False)
        reduced = {"can_read": True, "can_write": False, "can_read_conversations": False}
        self.assertEqual(self._permissions(self.issued), reduced)
        pending = self._exchange(self.pending)
        self.assertEqual(self._permissions(pending), reduced)
        self.projects.set_access(self.project["id"], "chatgpt", True, True, True)
        refreshed = oauth.refresh_access_token(
            self.vault, self.issued["refresh_token"], self.client["client_id"]
        )
        self.assertEqual(self._permissions(refreshed), reduced)
        self.assertEqual(self._permissions(self.issued), reduced)

    def test_read_reduction_does_not_affect_other_projects_or_providers(self):
        other_project = self._exchange(self._code(project=self.other["id"]))
        other_provider = self._exchange(self._code(provider="claude"))
        self.store.set_project_access(self.project["id"], "chatgpt", False, False, False)
        self.assertFalse(any(self._permissions(self.issued).values()))
        self.assertTrue(all(self._permissions(other_project).values()))
        self.assertTrue(all(self._permissions(other_provider).values()))

    def test_storage_failure_does_not_report_a_successful_grant_reduction(self):
        with (
            mock.patch("elesync.oauth._save_unlocked", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            self.projects.set_access(self.project["id"], "chatgpt", True, False, False)
        self.assertTrue(self.store.project_access(self.project["id"])[0]["can_write"])

    def test_mcp_session_checks_live_grants_and_never_expands_token_permissions(self):
        from tests.owner_fixture import owner_vault

        self.vault = self.vault / "encrypted"
        key = owner_vault(self, self.vault)
        self._seed_vault(key)
        from starlette.testclient import TestClient

        with mock.patch.dict(
            os.environ,
            home_only_env(
                {
                    "ELESYNC_MCP_RESOURCE": "https://server.example/mcp",
                    "ELESYNC_PROJECT_ID": self.project["id"],
                    "ELESYNC_PROJECT_PROVIDER": "chatgpt",
                }
            ),
            clear=True,
        ):
            server = mcp_server.build_server(
                str(self.vault), auth_token="owner-test-token", owner_key=key
            )
        self.addCleanup(server.elesync_store.close)
        with TestClient(server.streamable_http_app(), base_url="http://127.0.0.1:8000") as client:
            headers = {
                "Authorization": "Bearer " + self.issued["access_token"],
                "Accept": "application/json, text/event-stream",
            }

            def rpc(method, params, request_id=1):
                response = client.post(
                    "/mcp",
                    headers=headers,
                    json={"jsonrpc": "2.0", "id": request_id, "method": method, "params": params},
                )
                self.assertEqual(response.status_code, 200, response.text)
                if response.headers.get("mcp-session-id"):
                    headers["mcp-session-id"] = response.headers["mcp-session-id"]
                if response.headers.get("content-type", "").startswith("text/event-stream"):
                    return json.loads(
                        next(
                            line[6:]
                            for line in response.text.splitlines()
                            if line.startswith("data: ")
                        )
                    )
                return response.json()

            rpc(
                "initialize",
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "regression", "version": "1"},
                },
            )
            response = rpc(
                "tools/call",
                {"name": "remember", "arguments": {"content": "allowed before reduction"}},
                2,
            )
            self.assertFalse(response["result"].get("isError"), response)
            bootstrap = {
                "name": "project_bootstrap",
                "arguments": {"project_id": self.project["id"]},
            }
            response = rpc("tools/call", bootstrap, 6)
            self.assertFalse(response["result"].get("isError"), response)
            self.assertIn("allowed before reduction", response["result"]["content"][0]["text"])
            response = rpc(
                "tools/call",
                {"name": "project_bootstrap", "arguments": {"project_id": self.other["id"]}},
                7,
            )
            self.assertTrue(response["result"].get("isError"), response)
            # Bypass the normal saved-token reduction to exercise the per-call
            # live check independently, on an already established MCP session.
            with mock.patch("elesync.oauth.restrict_project_authorizations"):
                self.projects.set_access(self.project["id"], "chatgpt", True, False, False)
            response = rpc(
                "tools/call", {"name": "remember", "arguments": {"content": "must be denied"}}, 3
            )
            self.assertIn("read-only access", response["result"]["content"][0]["text"])
            self.assertNotIn("must be denied", [item.content for item in self.store.all()])
            # A later grant increase cannot widen an older delegation.
            self.projects.set_access(self.project["id"], "chatgpt", True, False, False)
            self.projects.set_access(self.project["id"], "chatgpt", True, True, True)
            response = rpc(
                "tools/call",
                {"name": "remember", "arguments": {"content": "still denied after increase"}},
                4,
            )
            self.assertIn("read-only access", response["result"]["content"][0]["text"])
            self.assertNotIn(
                "still denied after increase", [item.content for item in self.store.all()]
            )
            # Even a different valid header must not revive an established
            # session whose original OAuth authorization has been revoked.
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import sys; from elesync.oauth import revoke_token; assert revoke_token(sys.argv[1], sys.stdin.read())",
                    str(self.vault),
                ],
                input=self.issued["access_token"],
                text=True,
                check=True,
                timeout=30,
            )
            self.assertEqual(client.post("/mcp", headers=headers).status_code, 401)
            headers["Authorization"] = "Bearer owner-test-token"
            self.assertEqual(client.post("/mcp", headers=headers, json=bootstrap).status_code, 404)


if __name__ == "__main__":
    unittest.main()
