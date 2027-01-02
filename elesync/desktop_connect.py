"""Owner-controlled desktop workers, using the interpreter bundled by PyInstaller."""

import hashlib
import hmac
import json
import multiprocessing
import os
import re
import socket
import subprocess
import sys
import tempfile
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


def _tailscale(*args):
    try:
        data = json.loads(
            subprocess.check_output(
                ["tailscale", *args, "--json"],
                timeout=5,
                stdin=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env={k: v for k, v in os.environ.items() if not k.startswith("ELESYNC_")},
            )
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError("Check that Tailscale is installed, running and signed in.") from None
    if not isinstance(data, dict):
        raise ValueError("Cannot verify Tailscale configuration.")
    return data


def _funnel_host():
    info = _tailscale("status")
    node = info.get("Self") or {}
    host = (node.get("DNSName") or "").lower().rstrip(".")
    if (
        info.get("BackendState") != "Running"
        or not node.get("Online")
        or not host.endswith(".ts.net")
    ):
        raise ValueError("Sign in to Tailscale and enable MagicDNS first.")
    if _tailscale("serve", "status"):
        raise ValueError("Existing Tailscale routes detected. Use your own HTTPS hostname instead.")
    return host


def _run_funnel(control, target):
    """Own the foreground CLI independently so a hard desktop exit closes it."""
    from multiprocessing.connection import wait

    parent = multiprocessing.parent_process()
    if parent is None:
        return
    with control:
        env = {k: v for k, v in os.environ.items() if not k.startswith("ELESYNC_")}
        try:
            process = subprocess.Popen(
                ["tailscale", "funnel", "--https=443", target],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
            )
        except OSError:
            return
        try:
            while process.poll() is None:
                if wait([control, parent.sentinel], timeout=0.25):
                    break
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


class _Funnel:
    def __init__(self, target):
        from multiprocessing.util import Finalize

        context = multiprocessing.get_context("spawn")
        reader, self.writer = context.Pipe(duplex=False)
        self.worker = context.Process(target=_run_funnel, args=(reader, target), daemon=False)
        try:
            self.worker.start()
        except BaseException:
            self.writer.close()
            raise
        finally:
            reader.close()
        # Signal before multiprocessing joins non-daemon children at interpreter exit.
        self.signal_stop = Finalize(self, self.writer.close, exitpriority=10)

    def alive(self):
        return self.worker.is_alive()

    def close(self):
        self.signal_stop()
        self.worker.join()
        self.worker.close()


class DesktopConnector:
    def __init__(self):
        self.lock = threading.RLock()
        self.generation = 0
        self.children = {}
        self.funnel = None
        self.host = ""

        self.resume_error = False

    @staticmethod
    def preference(store):
        path = str(Path(store.vault_dir).resolve()).encode()
        return Path.home() / ".config" / "elesync" / "desktop" / hashlib.sha256(path).hexdigest()

    @staticmethod
    def signature(store, host):
        path = str(Path(store.vault_dir).resolve()).encode()
        return hmac.digest(
            store.key, b"desktop-funnel-v1\0" + path + b"\0" + host.encode(), "sha256"
        ).hex()

    def configure(self, store, host=None, *, funnel=False, remember=False):
        with self.lock:
            if self.status()["active"]:
                raise ValueError("A connector is already configured.")
            pref = self.preference(store)
            pref.unlink(missing_ok=True)
            self.resume_error = False
            self.start(store, host, funnel=funnel)
            if remember and funnel:
                try:
                    pref.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    with tempfile.NamedTemporaryFile(dir=pref.parent, delete=False) as out:
                        out.write(self.signature(store, self.host).encode())
                    os.replace(out.name, pref)
                except BaseException:
                    self.stop()
                    raise

    def disable(self, store):
        with self.lock:
            try:
                self.preference(store).unlink(missing_ok=True)
                self.resume_error = False
            finally:
                self.stop(verify=True)

    def restore(self, store):
        with self.lock:
            self.resume_error = False
            if not store.key or os.environ.get("ELESYNC_MCP_RESOURCE"):
                return
            try:
                pref = self.preference(store)
                if not pref.is_file():
                    return
                host = _funnel_host()
                if not hmac.compare_digest(pref.read_bytes(), self.signature(store, host).encode()):
                    raise ValueError("Consent does not match this vault and hostname.")
                self.start(store, host, funnel=True)
            except Exception:
                self.resume_error = True

    def stop(self, *, verify=False):
        with self.lock:
            owned = self.funnel is not None
            self.generation += 1
            if self.funnel is not None:
                self.funnel.close()
                self.funnel = None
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
            if verify and owned:
                # The preflight required an empty Serve configuration. Never
                # reset routes, even if another application added one later.
                try:
                    for _ in range(5):
                        if not _tailscale("serve", "status"):
                            return
                        time.sleep(0.25)
                except ValueError:
                    pass
                raise ValueError(
                    "Local connector stopped. Could not confirm Funnel closed. "
                    "Check Tailscale routing before reusing port 18081."
                )

    def status(self):
        with self.lock:
            if self.funnel is not None and not self.funnel.alive():
                self.stop()
            if self.children and any(not child.is_alive() for child in self.children.values()):
                self.stop()
            return {
                "active": bool(self.host),
                "funnel": self.funnel is not None,
                "url": f"https://{self.host}/mcp" if self.host else "",
            }

    def _publish(self, host, target):
        if _funnel_host() != host:
            raise ValueError("Tailscale hostname changed. Try again.")
        self.funnel = _Funnel(target)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if not self.funnel.alive() or any(not c.is_alive() for c in self.children.values()):
                break
            route = _tailscale("serve", "status")
            endpoint = host + ":443"
            for config in [route, *(route.get("Foreground") or {}).values()]:
                web = (config.get("Web") or {}).get(endpoint, {})
                if (config.get("AllowFunnel") or {}).get(endpoint) is True and web.get(
                    "Handlers", {}
                ).get("/", {}).get("Proxy") == target:
                    return
            time.sleep(0.5)
        raise ValueError(
            "Could not confirm the route. Check Tailscale Funnel permissions for HTTPS port 443."
        )

    def _watch(self, generation):
        # Never leave a public route targeting a port a failed worker has released.
        while True:
            time.sleep(0.25)
            with self.lock:
                if self.generation != generation or not self.status()["active"]:
                    return

    def start(self, store, host, *, funnel=False):
        from .managed import LOCAL, META, PORTS, probe

        if funnel:
            current = _funnel_host()
            if host is not None and current != host:
                raise ValueError("Tailscale hostname changed.")
            host = current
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
                if funnel:
                    self._publish(host, f"http://{LOCAL}:{PORTS['gateway']}")
                self.host = host
                if not self.status()["active"]:
                    raise ValueError("Connector stopped during startup.")
                threading.Thread(target=self._watch, args=(self.generation,), daemon=True).start()
                return self.status()
            except BaseException:
                self.stop()
                raise
