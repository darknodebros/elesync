"""Linux network regression. Run from the checkout with a private source IP.

python -m scripts.check_remote_auth 172.16.0.2
The source IP must belong to this machine. Only loopback listeners are used.
"""

import http.client
import ipaddress
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from elesync.config import save_config
from elesync.project_service import ProjectService
from elesync.store import MemoryStore
from elesync.web_auth import UserManager


@contextmanager
def serve(vault, *args):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = [sys.executable, "-m", "elesync", "--vault", str(vault), *args, "--port", str(port)]
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL)
    try:
        for _ in range(150):
            if process.poll() is not None:
                raise RuntimeError("Server exited during startup")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise TimeoutError("Server did not start")
        yield port
    finally:
        process.terminate()
        process.wait(timeout=10)


def run(source):
    ip = ipaddress.IPv4Address(source)
    if ip.is_loopback or ip.is_unspecified or not ip.is_private:
        raise ValueError("Supply the local private IPv4 address of a non-loopback interface")

    def check(port, path, expected, token=None, session=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5, source_address=(source, 0))
        try:
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            if path == "/mcp":
                headers.update(
                    {
                        "Accept": "application/json, text/event-stream",
                        "Content-Type": "application/json",
                    }
                )
                if session:
                    headers["Mcp-Session-Id"] = session
                request = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "external-check", "version": "1"},
                    },
                }
                if session:
                    request.update(method="tools/list", params={})
                conn.request("POST", path, body=json.dumps(request), headers=headers)
            else:
                conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            if response.status != expected:
                raise AssertionError((path, response.status, expected))
            print(source, path, expected)
            return response.getheader("Mcp-Session-Id")
        finally:
            conn.close()

    with tempfile.TemporaryDirectory() as root:
        for name in list(os.environ):
            if name.startswith("ELESYNC_"):
                del os.environ[name]
        os.environ.update(APPDATA=root, HOME=root)
        vault = Path(root) / "synthetic"
        with MemoryStore(vault) as store:
            projects = ProjectService(store)
            project = projects.create("Test")
            projects.set_access(project["id"], "claude", True, False, False)
        users = UserManager(vault / ".web_auth")
        users.add_user("owner", secrets.token_urlsafe())
        with serve(vault, "web", "--no-browser") as port:
            check(port, "/api/vault", 401)
            users.remove_user("owner")
            check(port, "/api/vault", 403)
        with serve(vault, "web", "--no-browser") as port:
            check(port, "/api/vault", 403)

        os.environ.update(
            ELESYNC_PROJECT_ID=project["id"],
            ELESYNC_PROJECT_PROVIDER="claude",
            ELESYNC_MCP_RESOURCE="https://synthetic.invalid/mcp",
        )
        token = secrets.token_urlsafe()
        if not save_config({"http": {"auth": {"token": token}}}):
            raise RuntimeError("Cannot create isolated config")
        with serve(vault, "serve", "--transport", "http") as port:
            check(port, "/mcp", 401)
            session = check(port, "/mcp", 200, token)
            if not session:
                raise AssertionError("MCP did not issue a session")
            check(port, "/mcp", 200, token, session)
            subprocess.run([sys.executable, "-m", "elesync", "auth", "revoke"], check=True)
            check(port, "/mcp", 401, token, session)
        with serve(vault, "serve", "--transport", "http") as port:
            check(port, "/mcp", 401)
            check(port, "/mcp", 401, token, session)


if __name__ == "__main__":
    run(sys.argv[1])
