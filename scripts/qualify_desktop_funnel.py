"""Linux loopback test. Real encrypted workers, disposable fake Tailscale executable."""

import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from elesync import desktop_connect, first_run, managed
from elesync.store import MemoryStore

STUB = r"""
import json, os, signal, sys
from pathlib import Path
marker = Path(__file__).with_name("route")
host = "test.example.ts.net"
if sys.argv[1:] == ["status", "--json"]:
    print(json.dumps({"BackendState":"Running","Self":{"Online":True,"DNSName":host+"."}}))
elif sys.argv[1:] == ["serve","status","--json"]:
    endpoint = host + ":443"
    route = {"AllowFunnel":{endpoint:True},"Web":{endpoint:{"Handlers":{"/":{"Proxy":"http://127.0.0.1:18081"}}}}}
    print(json.dumps({"Foreground":{"test":route}} if marker.exists() else {}))
elif sys.argv[1:] == ["funnel","--https=443","http://127.0.0.1:18081"]:
    signal.signal(signal.SIGTERM, lambda *_:sys.exit(0))
    try:
        marker.write_text(str(os.getpid()))
        signal.pause()
    finally:
        marker.unlink(missing_ok=True)
else:
    sys.exit(1)
"""


def closed():
    for role in ("gateway", "mcp"):
        with socket.socket() as sock:
            if sock.connect_ex((managed.LOCAL, managed.PORTS[role])) == 0:
                return False
    return True


def wait_for(predicate, seconds=15):
    until = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() > until:
            raise TimeoutError("Lifecycle check timed out")
        time.sleep(0.1)


def desktop(root, mode):
    os.environ["PATH"] = str(root)
    os.environ["HOME"] = str(root)
    os.environ.pop("ELESYNC_MCP_RESOURCE", None)
    vault = root / "vault"
    key = first_run.initialize(
        vault, "owner", "pilot-test-only", "pilot-test-only", confirm_key=lambda code: code
    )
    with MemoryStore(vault, key=key) as store:
        runtime = desktop_connect.DesktopConnector()
        try:
            runtime.restore(store)
            assert not runtime.status()["active"]
            runtime.configure(store, funnel=True, remember=mode == "stop")
            state = runtime.status()
            assert state["url"] == "https://test.example.ts.net/mcp"
            assert (root / "route").exists()
            if mode == "crash":
                os._exit(37)
            if mode == "stop":
                runtime.stop(verify=True)
                wait_for(closed)
                runtime = desktop_connect.DesktopConnector()
                runtime.restore(store)
                assert runtime.status()["funnel"] and (root / "route").exists()
                runtime.disable(store)
                runtime.restore(store)
                assert not runtime.status()["active"]
            elif mode == "tunnel":
                os.kill(int((root / "route").read_text()), signal.SIGTERM)
            else:
                runtime.children[mode].kill()
            wait_for(lambda: not (root / "route").exists() and closed())
            assert not runtime.status()["active"]
        finally:
            runtime.stop()


def main():
    if len(sys.argv) == 3:
        desktop(Path(sys.argv[1]), sys.argv[2])
        return
    if not sys.platform.startswith("linux") or not closed():
        raise SystemExit("Requires Linux and unused connector ports.")
    for mode in ("stop", "mcp", "gateway", "tunnel", "crash"):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            stub = root / "tailscale"
            stub.write_text("#!" + sys.executable + "\n" + STUB)
            stub.chmod(0o700)
            proc = subprocess.run([sys.executable, __file__, folder, mode], timeout=85)
            assert proc.returncode == (37 if mode == "crash" else 0)
            wait_for(lambda root=root: not (root / "route").exists() and closed())
            print("PASS", mode, flush=True)


if __name__ == "__main__":
    main()
