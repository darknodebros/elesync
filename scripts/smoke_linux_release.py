"""Exercise each frozen Linux executable and its bundled dashboard over HTTP."""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path


def smoke(binary: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="elesync-release-") as temporary:
        root = Path(temporary)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        from elesync.first_run import initialize

        password = secrets.token_urlsafe(24)
        initialize(root / "vault", "reviewer", password, password, confirm_key=lambda code: code)
        environment = {
            **os.environ,
            "HOME": str(root),
            "APPDATA": str(root / "config"),
            "ELESYNC_PASSPHRASE": password,
        }
        client = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()), urllib.request.ProxyHandler({})
        )
        with (root / "process.log").open("w+") as log:
            process = subprocess.Popen(
                [
                    str(binary.resolve()),
                    "--vault",
                    str(root / "vault"),
                    "web",
                    "--no-browser",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                origin = f"http://127.0.0.1:{port}"
                deadline = time.monotonic() + 90
                while True:
                    if process.poll() is not None:
                        raise RuntimeError(f"{binary} exited with {process.returncode}")
                    try:
                        with client.open(origin + "/", timeout=2) as response:
                            assert response.status == 200
                            assert b"EleSync" in response.read()
                        break
                    except (urllib.error.URLError, TimeoutError):
                        if time.monotonic() >= deadline:
                            raise RuntimeError(f"{binary} dashboard did not start") from None
                        time.sleep(0.5)
                with client.open(origin + "/service-worker.js", timeout=5) as response:
                    worker = response.read().decode()
                assets = set(re.findall(r"['\"](/static/[^'\"]+)['\"]", worker))
                assert {"/static/dashboard-connect.js", "/static/dashboard-pwa.js"} <= assets
                with client.open(origin + "/static/manifest.json", timeout=5) as response:
                    manifest = json.load(response)
                    assert manifest["share_target"]["action"] == "/share-target"
                    assets.update(icon["src"] for icon in manifest["icons"])
                for asset in sorted(assets):
                    with client.open(origin + asset, timeout=5) as response:
                        assert response.status == 200
                        assert len(response.read()) > 100, f"Missing bundled {asset}"
                print(f"PASS {binary.name} served {len(assets)} PWA assets and icons")

                def post(path, body):
                    request = urllib.request.Request(
                        origin + path,
                        data=json.dumps(body).encode(),
                        headers={"Content-Type": "application/json", "Origin": origin},
                    )
                    with client.open(request, timeout=60) as response:
                        return json.load(response)

                post("/api/login", {"username": "reviewer", "password": password})
                route = "/api/connect/runtime"
                state = post(route, {"action": "start", "host": "pilot.example.test"})
                assert state["active"] and state["url"] == "https://pilot.example.test/mcp"
                try:
                    for provider in ("chatgpt", "claude"):
                        plan = post("/api/connect", {"client": provider, "auth": "oauth"})
                        assert plan["server_url"] == state["url"] and "token" not in plan
                finally:
                    assert not post(route, {"action": "stop"})["active"]
                print(f"PASS {binary.name} encrypted login, bundled workers and both OAuth plans")
                request = urllib.request.Request(
                    origin + "/api/projects",
                    data=json.dumps({"name": "Synthetic release check"}).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with client.open(request, timeout=5) as response:
                    project = json.load(response)["id"]
                for operation in ("bootstrap", "delta", "health"):
                    url = f"{origin}/api/projects/{project}/{operation}"
                    with client.open(url, timeout=5) as response:
                        assert response.headers["Cache-Control"] == "no-store"
                        data = json.load(response)
                        if operation == "bootstrap":
                            assert data["project"]["id"] == project and data["context_revision"]
                        elif operation == "delta":
                            assert data["reset"] and data["snapshot"]["project"]["id"] == project
                        else:
                            assert (
                                data["project_id"] == project and data["status"] == "needs_review"
                            )
                print(f"PASS: {binary.name} serves dashboard and live Project Brain APIs")
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                log.seek(0)
                print(log.read())
                for desktop_log in root.rglob("EleSync.log"):
                    for line in desktop_log.read_text(errors="replace").splitlines():
                        if (
                            "unexpected error handling POST /api/connect/runtime:" in line
                            or line.startswith(("Waiting for gateway ", "Waiting for mcp "))
                        ):
                            print(line[:300])


if __name__ == "__main__":
    for argument in sys.argv[1:]:
        smoke(Path(argument))
