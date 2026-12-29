"""One foreground supervisor for the encrypted owner dashboard and remote connector."""

import getpass
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import web

LOCAL = "127.0.0.1"
PORTS = {"dashboard": 18080, "mcp": 18000, "gateway": 18081}
META = "/.well-known/oauth-protected-resource/mcp"
DISC = "/.well-known/oauth-authorization-server"
ALLOWED = {
    "GET": {
        "/mcp",
        META,
        META[:-4],
        DISC,
        "/oauth/authorize",
        "/login",
        "/static/login.js",
        "/static/login.css",
        "/static/dashboard-theme.js",
        "/static/Geist-Variable.woff2",
        "/static/GeistMono-Variable.woff2",
        "/static/elesync-favicon-cosmic.png",
    },
    "POST": {
        "/mcp",
        "/oauth/register",
        "/oauth/authorize",
        "/oauth/token",
        "/oauth/revoke",
        "/api/login",
        "/api/logout",
    },
    "DELETE": {"/mcp"},
}


class Gateway(web._Handler):
    def parse_request(self):
        if not super().parse_request():
            return False
        path = self.path.partition("?")[0]
        if (
            self.headers.get_all("Host") != [os.environ["ELESYNC_ALLOWED_HOSTS"]]
            or path not in ALLOWED.get(self.command, set())
            or urlsplit(self.path).path != path
        ):
            self.close_connection = True
            self.send_error(404)
            return False
        del self.headers["X-Forwarded-Proto"]
        self.headers["X-Forwarded-Proto"] = "https"
        return True

    def send_response(self, code, message=None):
        # No request targets, query strings, credentials, session IDs or bodies.
        if getattr(self, "path", "").partition("?")[0] == "/mcp":
            print(
                time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "gateway /mcp HTTP",
                int(code),
                flush=True,
            )
        return super().send_response(code, message)


def worker(role, vault, host, supervisor):
    from . import cli

    if sys.platform.startswith("linux"):
        import ctypes

        # A hard supervisor crash must not leave the unlocked vault serving.
        parent = int(supervisor)
        if ctypes.CDLL(None).prctl(1, signal.SIGTERM, 0, 0, 0) or os.getppid() != parent:
            return 1
    secret = sys.stdin.buffer.readline().rstrip(b"\n")
    if not secret:
        return 1
    os.environ["ELESYNC_PASSPHRASE"] = secret.decode()
    del secret
    if role == "mcp":
        return cli.main(
            [
                "--vault",
                vault,
                "serve",
                "--transport",
                "http",
                "--host",
                LOCAL,
                "--port",
                str(PORTS[role]),
                "--allowed-host",
                host,
            ]
        )
    if role == "gateway":
        web._Handler = Gateway
    web.serve(vault_dir=vault, host=LOCAL, port=PORTS[role], open_browser=False)
    return 0


def probe(role, host, path, expected, invalid=False):
    conn = http.client.HTTPConnection(LOCAL, PORTS[role], timeout=3)
    try:
        headers = {} if role == "dashboard" else {"Host": host}
        if invalid:
            headers["Authorization"] = "Bearer invalid-local-probe"
        conn.request("GET", path, headers=headers)
        response = conn.getresponse()
        data = response.read()
        if response.status != expected:
            raise RuntimeError(f"{role} {path} returned {response.status}, expected {expected}")
        return data
    except TimeoutError as exc:
        print(f"Waiting for {role} {path}", file=sys.stderr, flush=True)
        raise TimeoutError(f"{role} {path} timed out") from exc
    finally:
        conn.close()


def ready(host, children):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        for role, child in children.items():
            if child.poll() is not None:
                raise RuntimeError(f"{role} exited during startup ({child.returncode})")
        try:
            probe("dashboard", host, "/login", 200)
            probe("mcp", host, "/mcp", 401)
            probe("gateway", host, "/mcp", 401, invalid=True)
            break
        except (ConnectionRefusedError, TimeoutError):
            time.sleep(0.25)
    else:
        raise RuntimeError("Services did not become ready")
    if json.loads(probe("dashboard", host, META, 200))["resource"] != f"https://{host}/mcp":
        raise RuntimeError("Dashboard OAuth setup URL does not match the gateway")
    for path in ("/", "/api/memories", "/api/projects", "/api/keys", "/index.html"):
        probe("gateway", host, path, 404)
    for path, key, expected in [
        (META, "resource", f"https://{host}/mcp"),
        (DISC, "issuer", f"https://{host}"),
    ]:
        if json.loads(probe("gateway", host, path, 200))[key] != expected:
            raise RuntimeError("Wrong OAuth audience or issuer")


def stop(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=7)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def spawn(role, vault, host, password):
    env = {k: v for k, v in os.environ.items() if not k.startswith("ELESYNC_")}
    env["ELESYNC_DIR"] = str(vault)
    env["ELESYNC_MCP_RESOURCE"] = f"https://{host}/mcp"
    if role != "dashboard":
        env.update(
            ELESYNC_ALLOWED_HOSTS=host,
            ELESYNC_MCP_UPSTREAM_PORT=str(PORTS["mcp"]),
        )
    # Use the same installed package or unpacked bundle, ignoring cwd and PYTHONPATH.
    root = Path(__file__).resolve().parents[1]
    command = [
        sys.executable,
        "-IBS" if sys.flags.no_site else "-IB",
        "-c",
        "import sys; sys.path[:0]=sys.argv[1:3]; from elesync.managed import worker; "
        "sys.exit(worker(*sys.argv[3:]))",
        str(root),
        str(root / "vendor"),
        role,
        str(vault),
        host,
        str(os.getpid()),
    ]
    child = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, start_new_session=True)
    try:
        with child.stdin:
            child.stdin.write(password + b"\n")
        return child
    except BaseException:
        stop(child)
        raise


def supervise(vault, host, password, funnel=False):
    children = {}
    failures = 0
    try:
        for role in PORTS:
            children[role] = spawn(role, vault, host, password)
        ready(host, children)
        print(f"Supervisor PID {os.getpid()} | Ctrl+C stops the managed group.", flush=True)
        for role, child in children.items():
            print(f"{role} PID {child.pid} on {LOCAL}:{PORTS[role]}", flush=True)
        print("READY dashboard http://127.0.0.1:18080, private gateway 127.0.0.1:18081", flush=True)
        if funnel:
            children["funnel"] = subprocess.Popen(
                ["tailscale", "funnel", "--https=443", "http://127.0.0.1:18081"],
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        while True:
            time.sleep(0.5)
            for role, child in list(children.items()):
                if child.poll() is None:
                    continue
                if role == "funnel" or failures >= 3:
                    raise RuntimeError(f"{role} stopped. Shutting down the managed group.")
                failures += 1
                print(f"{role} exited. Recovery {failures}/3", flush=True)
                time.sleep(failures)
                children[role] = spawn(role, vault, host, password)
                ready(host, children)
                print(f"Recovered {role} PID {children[role].pid}", flush=True)
    finally:
        for child in reversed(list(children.values())):
            stop(child)


def run(args):
    from . import cli, crypto, first_run

    if os.name != "posix" or getattr(sys, "frozen", False):
        raise ValueError("Managed startup currently requires a POSIX Python installation.")
    import resource

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    host = args.allowed_host.lower()
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if len(host) > 253 or not re.fullmatch(rf"{label}(?:[.]{label})+", host):
        raise ValueError("Supply the DNS hostname only, without scheme, path or port.")
    if not sys.stdin.isatty():
        raise ValueError("Unlock the vault in an interactive terminal.")
    for port in PORTS.values():
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((LOCAL, port))
                sock.listen()
            except OSError as exc:
                raise RuntimeError(
                    f"Cannot start on {LOCAL}:{port}. Check the existing listener. No services started."
                ) from exc
    if args.funnel:
        status = json.loads(subprocess.check_output(["tailscale", "status", "--json"], timeout=10))
        if status["Self"]["DNSName"].lower().rstrip(".") != host:
            raise ValueError("Funnel hostname differs from this machine's Tailscale DNS name.")
        if json.loads(
            subprocess.check_output(["tailscale", "serve", "status", "--json"], timeout=10)
        ):
            raise ValueError("Existing Tailscale routing configuration. Leave --funnel off.")
    vault = cli._resolve_vault(args).absolute()
    if first_run.needs_setup(vault):
        first_run.prompt(vault)
    if not (vault / ".owner-vault").is_file() or not crypto.is_encrypted(vault):
        raise ValueError("Managed startup requires an encrypted owner vault.")
    password = getpass.getpass("Unlock owner vault: ").encode()
    if not password or b"\n" in password or b"\0" in password:
        raise ValueError("Invalid passphrase input")

    def interrupt(*_):
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGTERM, interrupt)
    try:
        supervise(vault, host, password, args.funnel)
    except KeyboardInterrupt:
        print("Managed services stopped.")
    finally:
        signal.signal(signal.SIGTERM, previous)
    return 0
