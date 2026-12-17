"""Exercise isolated MCP mTLS, revocation and project boundaries over loopback."""

import json
import os
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from elesync import oauth
from elesync.auth import setup_mtls
from elesync.config import save_config
from elesync.project_service import ProjectService
from elesync.store import MemoryStore


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        vault = root / "vault"
        os.environ["APPDATA"] = str(root)
        paths = setup_mtls(root / "certs")
        bearer = "synthetic-bearer-one"
        config = {"http": {"auth": {"token": bearer, "mode": "token", "mtls": paths}}}
        assert save_config(config)
        with MemoryStore(vault) as store:
            service = ProjectService(store)
            a = service.create("Synthetic A")["id"]
            b = service.create("Synthetic B")["id"]
            service.set_access(a, "claude", True, True, False)
            service.set_access(b, "chatgpt", True, True, False)

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        # Since 1.24.82 every OAuth token is bound to this audience, and the
        # server refuses OAuth entirely without it. The child server inherits it.
        resource = f"https://127.0.0.1:{port}/mcp"
        os.environ["ELESYNC_MCP_RESOURCE"] = resource
        assert oauth.configured_resource() == resource

        def issue(project, provider, writable=True):
            client = oauth.register_client(vault, provider, ["https://example.test/callback"])
            verifier = secrets.token_urlsafe(48)  # RFC 7636: 43 to 128 characters
            code = oauth.create_code(
                vault,
                client["client_id"],
                "https://example.test/callback",
                oauth._pkce_challenge(verifier),
                project,
                {"can_read": True, "can_write": writable},
                provider=provider,
                resource=resource,
            )
            return oauth.exchange_code(
                vault,
                code,
                client["client_id"],
                "https://example.test/callback",
                verifier,
                expected_resource=resource,
            )["access_token"]

        token_a = issue(a, "claude")
        token_b = issue(b, "chatgpt")
        token_readonly = issue(b, "chatgpt", writable=False)
        proc = subprocess.Popen(
            [
                *([sys.argv[1]] if len(sys.argv) > 1 else [sys.executable, "-m", "elesync"]),
                "--vault",
                str(vault),
                "serve",
                "--transport",
                "http",
                "--port",
                str(port),
            ],
            env={**os.environ, "ELESYNC_PROJECT_ID": a, "ELESYNC_PROJECT_PROVIDER": "claude"},
            stdout=subprocess.DEVNULL,
        )
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("server exited")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("server did not start")
            ctx = ssl.create_default_context(cafile=paths["ca_cert"])
            ctx.load_cert_chain(str(root / "certs/client.crt"), str(root / "certs/client.key"))
            url = resource
            with httpx.Client(verify=ctx, trust_env=False, timeout=20) as client:

                def request(token, method, params=None, session=None, num=1):
                    headers = {
                        "Authorization": "Bearer " + token,
                        "Accept": "application/json, text/event-stream",
                    }
                    if session:
                        headers["Mcp-Session-Id"] = session
                    body = {"jsonrpc": "2.0", "id": num, "method": method, "params": params or {}}
                    return client.post(url, headers=headers, json=body)

                def init(token):
                    r = request(
                        token,
                        "initialize",
                        {
                            "protocolVersion": "2025-03-26",
                            "capabilities": {},
                            "clientInfo": {"name": "synthetic", "version": "1"},
                        },
                    )
                    assert r.status_code == 200, r.text
                    return r.headers["mcp-session-id"]

                def call(token, session, name, args=None):
                    return request(
                        token, "tools/call", {"name": name, "arguments": args or {}}, session
                    )

                sa, sb, sc = init(token_a), init(token_b), init(bearer)
                sr = init(token_readonly)
                denied = call(token_readonly, sr, "remember", {"content": "must not be saved"})
                assert denied.status_code == 200 and "read-only access" in denied.text, denied.text
                for token, session, content in [
                    (token_a, sa, "amber kiwi unique 471"),
                    (token_b, sb, "violet mango unique 982"),
                ]:
                    result = call(token, session, "remember", {"content": content})
                    assert result.status_code == 200 and 'isError":true' not in result.text, (
                        result.text
                    )
                aa = call(token_a, sa, "recall", {"query": "unique"}).text
                bb = call(token_b, sb, "recall", {"query": "unique"}).text
                assert "amber kiwi" in aa and "violet mango" not in aa, aa
                assert "violet mango" in bb and "amber kiwi" not in bb, bb

                def rpc_result(response):
                    assert response.status_code == 200
                    data = (
                        next(
                            line[6:]
                            for line in response.text.splitlines()
                            if line.startswith("data: ")
                        )
                        if response.headers["content-type"].startswith("text/event-stream")
                        else response.text
                    )
                    return json.loads(data)["result"]

                listed = rpc_result(request(token_b, "tools/list", {}, sb))
                annotations = {tool["name"]: tool["annotations"] for tool in listed["tools"]}
                assert len(annotations) == 23
                assert annotations["recall"]["readOnlyHint"]
                assert annotations["remember"]["destructiveHint"]
                for name in ("job_run_propose", "decision_propose", "project_definition_propose"):
                    assert annotations[name]["idempotentHint"]
                assert not annotations["save_project_document"]["idempotentHint"]
                print("PASS annotated MCP tool discovery")

                def brain(token, session, name, *, denied=False, **args):
                    response = call(token, session, name, {"project_id": b, **args})
                    result = rpc_result(response)
                    assert bool(result.get("isError")) == denied, name
                    if denied:
                        assert "Synthetic checkpoint" not in response.text
                        return None
                    return json.loads(result["content"][0]["text"])

                baseline = brain(token_readonly, sr, "context_delta")
                args = dict(
                    title="Synthetic checkpoint",
                    completed=["Checked reports"],
                    remaining=["Review"],
                    blockers=[],
                    evidence_ids=[],
                    request_id="remote-retry",
                    base_revision=baseline["snapshot"]["context_revision"],
                )
                brain(token_readonly, sr, "handoff_create", denied=True, **args)
                step = brain(token_b, sb, "handoff_create", **args)
                assert brain(token_b, sb, "handoff_create", **args) == step
                resume = {"checkpoint_id": step["id"]}
                brain(token_a, sa, "handoff_resume", denied=True, **resume)
                assert not brain(token_readonly, sr, "handoff_resume", **resume)["stale"]
                assert brain(token_b, sb, "context_delta", cursor=baseline["cursor"])["reset"]
                delta = brain(token_readonly, sr, "context_delta", cursor=baseline["cursor"])
                assert delta["sections"]["checkpoints"]["order"] == [step["id"]]
                with MemoryStore(vault) as store:
                    store.save_project_document(b, "Follow up", "Review the next report", "task")
                assert brain(token_readonly, sr, "handoff_resume", **resume)["stale"]
                assert any(
                    finding["code"] == "stale_handoff"
                    for finding in brain(token_readonly, sr, "context_health")["findings"]
                )
                print("PASS Project Brain OAuth handoff, scoped deltas and health")
                assert call(token_a, sb, "memory_status").status_code in (403, 404)
                with MemoryStore(vault) as store:
                    ProjectService(store).set_access(a, "claude", True, False, False)
                for token, session in [(token_a, sa), (bearer, sc)]:
                    denied = call(token, session, "remember", {"content": "blocked reduction"})
                    assert "read-only access" in denied.text, denied.text
                    assert "amber kiwi" in call(token, session, "recall", {"query": "unique"}).text
                print("PASS session binding and live OAuth and bearer write reduction")
                assert oauth.revoke_token(vault, token_a)
                assert call(token_a, sa, "memory_status").status_code == 401
                assert request(token_a, "initialize", {}).status_code == 401
                assert call(token_b, sb, "memory_status").status_code == 200
                assert call(token_readonly, sr, "memory_status").status_code == 200
                assert call(bearer, sc, "memory_status").status_code == 200
                config["http"]["auth"]["token"] = "synthetic-bearer-two"
                assert save_config(config)
                assert call(bearer, sc, "memory_status").status_code == 401
                assert init("synthetic-bearer-two")
                assert call(token_b, sb, "memory_status").status_code == 200
                config["http"]["auth"].pop("token")
                assert save_config(config)
                assert request("synthetic-bearer-two", "initialize", {}).status_code == 401
                assert call(token_b, sb, "memory_status").status_code == 200
                with MemoryStore(vault) as store:
                    assert ProjectService(store).revoke_access(b, "chatgpt")
                assert call(token_b, sb, "memory_status").status_code == 401
                assert call(token_readonly, sr, "memory_status").status_code == 401
                assert (
                    call(
                        token_readonly, sr, "handoff_resume", {"project_id": b, **resume}
                    ).status_code
                    == 401
                )
                print(
                    "PASS: verified mTLS; two isolated project grants; memory write and recall; existing and new requests revoked; bearer rotation; unrelated grant remains valid"
                )
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
