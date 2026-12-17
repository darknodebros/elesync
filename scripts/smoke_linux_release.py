"""Exercise each frozen Linux executable and its bundled dashboard over HTTP."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def smoke(binary: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="elesync-release-") as temporary:
        root = Path(temporary)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        environment = {**os.environ, "APPDATA": str(root / "config")}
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
                        with urllib.request.urlopen(origin + "/", timeout=2) as response:
                            assert response.status == 200
                            assert b"EleSync" in response.read()
                        break
                    except (urllib.error.URLError, TimeoutError):
                        if time.monotonic() >= deadline:
                            raise RuntimeError(f"{binary} dashboard did not start") from None
                        time.sleep(0.5)
                with urllib.request.urlopen(origin + "/service-worker.js", timeout=5) as response:
                    worker = response.read().decode()
                assets = set(re.findall(r"['\"](/static/[^'\"]+)['\"]", worker))
                assert {"/static/dashboard-connect.js", "/static/dashboard-pwa.js"} <= assets
                with urllib.request.urlopen(
                    origin + "/static/manifest.json", timeout=5
                ) as response:
                    manifest = json.load(response)
                    assert manifest["share_target"]["action"] == "/share-target"
                    assets.update(icon["src"] for icon in manifest["icons"])
                for asset in sorted(assets):
                    with urllib.request.urlopen(origin + asset, timeout=5) as response:
                        assert response.status == 200
                        assert len(response.read()) > 100, f"Missing bundled {asset}"
                print(f"PASS {binary.name} served {len(assets)} PWA assets and icons")
                request = urllib.request.Request(
                    origin + "/api/projects",
                    data=json.dumps({"name": "Synthetic release check"}).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(request, timeout=5) as response:
                    project = json.load(response)["id"]
                for operation in ("bootstrap", "delta", "health"):
                    url = f"{origin}/api/projects/{project}/{operation}"
                    with urllib.request.urlopen(url, timeout=5) as response:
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


if __name__ == "__main__":
    for argument in sys.argv[1:]:
        smoke(Path(argument))
