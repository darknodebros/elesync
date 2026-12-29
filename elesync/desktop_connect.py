"""Owner-controlled desktop workers, using the interpreter bundled by PyInstaller."""

import multiprocessing
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path

from . import crypto


def _serve(role, vault, host, key):
    from . import managed, web
    from .mcp_server import build_server

    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = sys.stdout
    for name in list(os.environ):
        if name.startswith("ELESYNC_"):
            del os.environ[name]
    os.environ.update(
        ELESYNC_DIR=vault,
        ELESYNC_ALLOWED_HOSTS=host,
        ELESYNC_MCP_RESOURCE=f"https://{host}/mcp",
        ELESYNC_MCP_UPSTREAM_PORT=str(managed.PORTS["mcp"]),
    )

    # Stop an orphaned worker if the desktop owner process disappears.
    def watch():
        parent = multiprocessing.parent_process()
        if parent is not None:
            parent.join()
            os._exit(1)

    threading.Thread(target=watch, daemon=True).start()
    crypto.check_owner_key(vault, key)
    if role == "mcp":
        server = build_server(
            vault, host=managed.LOCAL, port=managed.PORTS[role], allowed_hosts=[host], owner_key=key
        )
        server.run(transport="streamable-http")
    else:
        web._Handler = managed.Gateway
        web.serve(
            vault_dir=vault,
            host=managed.LOCAL,
            port=managed.PORTS[role],
            open_browser=False,
            owner_key=key,
        )


class DesktopConnector:
    def __init__(self):
        self.lock = threading.RLock()
        self.children = {}
        self.host = ""

    def stop(self):
        with self.lock:
            for child in reversed(list(self.children.values())):
                if child.is_alive():
                    child.terminate()
                    child.join(5)
                    if child.is_alive():
                        child.kill()
                child.join()
                child.close()
            self.children.clear()
            self.host = ""

    def status(self):
        with self.lock:
            if self.children and any(not child.is_alive() for child in self.children.values()):
                self.stop()
            return {
                "active": bool(self.host),
                "url": f"https://{self.host}/mcp" if self.host else "",
            }

    def start(self, store, host):
        from .managed import LOCAL, META, PORTS, probe

        if not isinstance(host, str):
            raise ValueError("Enter the public hostname.")
        host = host.strip().lower()
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if len(host) > 253 or not re.fullmatch(
            rf"{label}(?:[.]{label})+[.][a-z]{{2,63}}|{label}[.][a-z]{{2,63}}", host
        ):
            raise ValueError("Enter the HTTPS hostname only, without scheme, path or port.")
        vault = Path(store.vault_dir)
        if not store.key or not (vault / ".owner-vault").is_file():
            raise ValueError("Unlock an encrypted owner vault first.")
        crypto.check_owner_key(vault, store.key)
        with self.lock:
            if self.status()["active"] or os.environ.get("ELESYNC_MCP_RESOURCE"):
                raise ValueError("A connector is already configured.")
            for role in ("gateway", "mcp"):
                with socket.socket() as sock:
                    try:
                        if os.name == "posix":
                            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                        sock.bind((LOCAL, PORTS[role]))
                        sock.listen()
                    except OSError as exc:
                        raise ValueError(f"Local port {PORTS[role]} is busy.") from exc
            try:
                for role in ("mcp", "gateway"):
                    child = multiprocessing.get_context("spawn").Process(
                        target=_serve, args=(role, str(vault), host, store.key), daemon=True
                    )
                    child.start()
                    self.children[role] = child
                deadline = time.monotonic() + 40
                while time.monotonic() < deadline:
                    if any(not c.is_alive() for c in self.children.values()):
                        raise RuntimeError("Connector worker exited during startup.")
                    try:
                        probe("mcp", host, "/mcp", 401)
                        probe("gateway", host, "/mcp", 401, True)
                        probe("gateway", host, "/api/projects", 404)
                        probe("gateway", host, META, 200)
                        break
                    except (ConnectionRefusedError, TimeoutError):
                        time.sleep(0.25)
                else:
                    raise RuntimeError("Connector startup timed out.")
                self.host = host
                return self.status()
            except BaseException:
                self.stop()
                raise
