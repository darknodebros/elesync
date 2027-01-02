"""Loopback-only encrypted owner, gateway and worker recovery exercise."""

import os
import secrets
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import httpx

from elesync import first_run, managed, oauth
from elesync.project_service import ProjectService
from elesync.store import MemoryStore


def main():
    with tempfile.TemporaryDirectory() as root:
        vault = Path(root) / "vault"
        os.environ["APPDATA"] = str(Path(root) / "state")
        os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"]
        password = "Synthetic-only-56-staging"
        key = first_run.initialize(vault, "owner", password, password, confirm_key=lambda key: key)
        resource = "https://trial.example.test/mcp"
        with MemoryStore(vault, key=key) as store:
            service = ProjectService(store)
            project = service.create("Pilot")["id"]
            for provider in ("chatgpt", "claude"):
                service.set_access(project, provider, True, True, False)

        def issue(provider):
            callback = "https://client.example.test/callback"
            client_id = oauth.register_client(vault, provider, [callback])["client_id"]
            verifier = secrets.token_urlsafe(48)
            code = oauth.create_code(
                vault,
                client_id,
                callback,
                oauth._pkce_challenge(verifier),
                project,
                {"can_read": True, "can_write": True},
                provider=provider,
                resource=resource,
            )
            return oauth.exchange_code(
                vault, code, client_id, callback, verifier, expected_resource=resource
            )["access_token"]

        revoked, survivor = issue("claude"), issue("chatgpt")

        def rpc(token, session=None, name="list_projects", arguments=None):
            headers = {
                "Host": "trial.example.test",
                "Authorization": "Bearer " + token,
                "Accept": "application/json, text/event-stream",
            }
            if session:
                headers["Mcp-Session-Id"] = session
            params = (
                {"name": name, "arguments": arguments or {}}
                if session
                else {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "synthetic", "version": "1"},
                }
            )
            with httpx.Client(timeout=8, trust_env=False) as client:
                return client.post(
                    "http://127.0.0.1:18081/mcp",
                    headers=headers,
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call" if session else "initialize",
                        "params": params,
                    },
                )

        def assert_access():
            session = rpc(survivor).headers["Mcp-Session-Id"]
            assert project[:8] in rpc(survivor, session).text
            return session

        ready = managed.ready
        stages = []
        launched = []

        def check(host, children):
            launched.extend(children.values())
            ready(host, children)
            assert managed.probe("gateway", host, "/mcp", 401) == b""
            managed.probe("gateway", "other.example.test", "/login", 404)
            stages.append({role: proc.pid for role, proc in children.items()})
            if len(stages) == 1:
                session = assert_access()
                old_session = rpc(revoked).headers["Mcp-Session-Id"]
                saved = rpc(
                    revoked,
                    old_session,
                    "remember",
                    {"content": "persistent kiwi", "source": "spoof"},
                )
                assert "Saved" in saved.text, saved.status_code
                with MemoryStore(vault, key=key) as store:
                    assert ProjectService(store).revoke_access(project, "claude")
                calls = (
                    "list_projects",
                    "memory_status",
                    "recall",
                    "recall_project",
                    "project_bootstrap",
                )
                with ThreadPoolExecutor(max_workers=5) as pool:
                    results = list(
                        pool.map(lambda name: rpc(revoked, old_session, name).status_code, calls)
                    )
                assert results == [401] * 5, results
                assert project[:8] in rpc(survivor, session).text
                print("PASS concurrent revocation through loopback gateway", results)
                children["mcp"].kill()
                children["mcp"].wait()
            else:
                assert rpc(revoked).status_code == 401
                session = assert_access()
                response = rpc(survivor, session, "recall", {"query": "kiwi"})
                assert "persistent kiwi" in response.text and "/claude]" in response.text
                if len(stages) == 4:
                    raise KeyboardInterrupt
                role = "gateway" if len(stages) == 2 else "dashboard"
                children[role].kill()
                children[role].wait()

        with patch.object(managed, "ready", check):
            try:
                managed.supervise(vault, "trial.example.test", password.encode())
            except KeyboardInterrupt:
                pass
        assert len(stages) == 4
        for before, after, expected in zip(
            stages[:-1], stages[1:], ("mcp", "gateway", "dashboard"), strict=True
        ):
            assert [role for role in before if before[role] != after[role]] == [expected]
        assert all(child.poll() is not None for child in launched)
        print(
            "PASS encrypted startup, gateway boundary, MCP, gateway and dashboard crash recovery and shutdown"
        )


if __name__ == "__main__":
    main()
