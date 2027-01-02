import base64
import socket
import subprocess
import sys
import threading
import time
from http.server import HTTPServer
from unittest.mock import patch

import pytest

from elesync import cli, cli_session, crypto, first_run, recovery, web
from elesync.store import MemoryStore


@pytest.mark.parametrize("interrupt", [False, True])
def test_scrollback_warning(monkeypatch, capsys, interrupt):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    with patch(
        "getpass.getpass",
        return_value="sample",
        side_effect=KeyboardInterrupt if interrupt else None,
    ):
        if interrupt:
            with pytest.raises(KeyboardInterrupt):
                recovery.terminal_confirm("sample")
        else:
            assert recovery.terminal_confirm("sample") == "sample"
    output = capsys.readouterr().err
    assert "scrollback" in output and output.count("sample") == 1


@pytest.mark.parametrize("args", [["add", "note"], ["web"]])
def test_setup_instructions(tmp_path, monkeypatch, capsys, args):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert cli.main(["--vault", str(tmp_path), *args]) != 0
    assert "terminal first, then the dashboard opens" in capsys.readouterr().err


def test_head_matches_get(tmp_path):
    with (
        MemoryStore(tmp_path) as store,
        patch.object(web._state, "store", store),
        HTTPServer(("127.0.0.1", 0), web._Handler) as server,
    ):
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def request(method, path):
            with socket.create_connection(server.server_address, timeout=4) as conn:
                conn.sendall(
                    f"{method} {path} HTTP/1.0\r\nHost: 127.0.0.1:{server.server_port}\r\n\r\n".encode()
                )
                head, body = conn.makefile("rb").read().split(b"\r\n\r\n", 1)
                return [line for line in head.splitlines() if not line.startswith(b"Date:")], body

        try:
            for path in ("/", "/login", "/static/dashboard.js", "/static/missing.js", "/api/me"):
                headers, _ = request("GET", path)
                assert b"501" not in headers[0]
                assert request("HEAD", path) == (headers, b"")
        finally:
            server.shutdown()
            thread.join()


def test_owner_diagnostics(tmp_path):
    password = "sample-long-password"
    key = first_run.initialize(tmp_path, "owner", password, password, confirm_key=lambda code: code)
    meta = crypto.read_meta(tmp_path)
    assert recovery.unlock_owner(tmp_path, meta, password) == key
    with pytest.raises(PermissionError, match="Password not accepted"):
        recovery.unlock_owner(tmp_path, meta, "wrong")
    for blob in ("broken", base64.b64encode(bytes(72)).decode()):
        with pytest.raises(ValueError, match="verified backup"):
            recovery.unlock_owner(tmp_path, dict(meta, wrapped_key=blob), password)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux session keyring")
def test_cli_session(tmp_path, monkeypatch):
    monkeypatch.delenv("ELESYNC_PASSPHRASE", raising=False)
    try:
        cli_session.clear(tmp_path)
    except OSError:
        pytest.skip("kernel session keyring unavailable")
    password = "sample-long-password"
    key = first_run.initialize(tmp_path, "owner", password, password, confirm_key=lambda code: code)
    args = ["--vault", str(tmp_path)]
    try:
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("getpass.getpass", return_value=password),
        ):
            assert cli.main(args + ["unlock", "session"]) == 0
        assert cli_session.cached(tmp_path) == key
        assert cli_session.cached(tmp_path / "other") is None
        subprocess.run(
            [sys.executable, "-m", "elesync", *args, "add", "test marker"],
            check=True,
            stdin=subprocess.DEVNULL,
            timeout=20,
        )
        assert cli.main(args + ["lock"]) == 0
        assert cli_session.cached(tmp_path) is None
        cli_session._save(tmp_path, key, 2)
        assert cli_session.cached(tmp_path) == key
        time.sleep(3)
        assert cli_session.cached(tmp_path) is None
    finally:
        cli_session.clear(tmp_path)
