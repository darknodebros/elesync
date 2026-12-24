"""One-command local MCP client wiring through `ele connect`."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from elesync import cli, onboarding


class TestClientConfigPaths(unittest.TestCase):
    def test_claude_desktop_paths_follow_the_operating_system(self) -> None:
        home = Path("/Users/pat")
        with (
            mock.patch.object(onboarding.Path, "home", return_value=home),
            mock.patch.object(onboarding, "_IS_WINDOWS", False),
        ):
            with mock.patch.object(onboarding.sys, "platform", "darwin"):
                self.assertEqual(
                    onboarding.default_config_path_for_target("claude-desktop"),
                    home / "Library/Application Support/Claude/claude_desktop_config.json",
                )
            with mock.patch.object(onboarding.sys, "platform", "linux"):
                self.assertEqual(
                    onboarding.default_config_path_for_target("claude-desktop"),
                    home / ".config/Claude/claude_desktop_config.json",
                )

        roaming = Path("/tmp/Roaming")
        with (
            mock.patch.object(onboarding, "_IS_WINDOWS", True),
            mock.patch.object(onboarding.sys, "platform", "win32"),
            mock.patch.dict(os.environ, {"APPDATA": str(roaming)}, clear=False),
            mock.patch.object(onboarding.Path, "home", return_value=Path("/Users/pat")),
        ):
            self.assertEqual(
                onboarding.default_config_path_for_target("claude-desktop"),
                roaming / "Claude/claude_desktop_config.json",
            )

    def test_cursor_claude_code_and_windsurf_use_home_relative_paths(self) -> None:
        home = Path("/Users/pat")
        with mock.patch.object(onboarding.Path, "home", return_value=home):
            self.assertEqual(
                onboarding.default_config_path_for_target("cursor"),
                home / ".cursor" / "mcp.json",
            )
            self.assertEqual(
                onboarding.default_config_path_for_target("windsurf"),
                home / ".codeium" / "windsurf" / "mcp_config.json",
            )
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("CLAUDE_CONFIG_DIR", None)
                self.assertEqual(
                    onboarding.default_config_path_for_target("claude-code"),
                    home / ".claude.json",
                )

    def test_claude_code_honours_claude_config_dir(self) -> None:
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/tmp/claude-home"}):
            self.assertEqual(
                onboarding.default_config_path_for_target("claude-code"),
                Path("/tmp/claude-home/.claude.json"),
            )

    def test_claude_code_is_not_detected_just_because_home_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with (
                mock.patch.object(onboarding.Path, "home", return_value=home),
                mock.patch.dict(os.environ, {}, clear=False),
            ):
                os.environ.pop("CLAUDE_CONFIG_DIR", None)
                found = {
                    client["target"]
                    for client in onboarding.detect_local_clients()
                    if client["target"] == "claude-code"
                }
                self.assertEqual(found, set())
                (home / ".claude").mkdir()
                found = {
                    client["target"]
                    for client in onboarding.detect_local_clients()
                    if client["target"] == "claude-code"
                }
                self.assertEqual(found, {"claude-code"})


class TestWireClientConfig(unittest.TestCase):
    def test_fresh_config_is_created(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "mcp.json"
            result = onboarding.wire_client_config(
                cfg, vault_dir=str(Path(tmp) / "vault"), target="cursor"
            )
            self.assertTrue(cfg.exists())
            self.assertFalse(result["backed_up"])
            data = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertEqual(list(data["mcpServers"]), ["elesync"])
            self.assertEqual(
                data["mcpServers"]["elesync"]["env"]["ELESYNC_DIR"], str(Path(tmp) / "vault")
            )

    def test_merge_preserves_existing_servers_and_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "mcp.json"
            cfg.write_text(
                json.dumps(
                    {
                        "theme": "dark",
                        "mcpServers": {"other": {"command": "other-server"}},
                    }
                ),
                encoding="utf-8",
            )
            onboarding.wire_client_config(
                cfg, vault_dir=str(Path(tmp) / "vault"), target="windsurf"
            )
            data = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertEqual(data["theme"], "dark")
            self.assertEqual(data["mcpServers"]["other"]["command"], "other-server")
            self.assertIn("elesync", data["mcpServers"])

    def test_existing_config_is_backed_up_with_a_timestamp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "claude_desktop_config.json"
            original = {"mcpServers": {"keep": {"command": "x"}}}
            cfg.write_text(json.dumps(original), encoding="utf-8")
            result = onboarding.wire_client_config(
                cfg, vault_dir=str(Path(tmp) / "vault"), target="claude-desktop"
            )
            self.assertTrue(result["backed_up"])
            backups = list(Path(tmp).glob("claude_desktop_config.json.*.bak"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(json.loads(backups[0].read_text(encoding="utf-8")), original)

    def test_dry_run_does_not_write_or_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "mcp.json"
            original = {"mcpServers": {"other": {"command": "x"}}}
            cfg.write_text(json.dumps(original), encoding="utf-8")
            result = onboarding.wire_client_config(
                cfg,
                vault_dir=str(Path(tmp) / "vault"),
                target="cursor",
                dry_run=True,
            )
            self.assertTrue(result["dry_run"])
            self.assertFalse(result["backed_up"])
            self.assertEqual(json.loads(cfg.read_text(encoding="utf-8")), original)
            self.assertEqual(list(Path(tmp).glob("*.bak")), [])
            self.assertIn("elesync", result["config"]["mcpServers"])
            self.assertIn("other", result["config"]["mcpServers"])

    def test_wiring_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "mcp.json"
            vault = str(Path(tmp) / "vault")
            onboarding.wire_client_config(cfg, vault_dir=vault, target="cursor")
            second = onboarding.wire_client_config(cfg, vault_dir=vault, target="cursor")
            data = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertTrue(second["updated_existing"])
            self.assertEqual(list(data["mcpServers"]), ["elesync"])

    def test_claude_code_entry_includes_stdio_type(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / ".claude.json"
            cfg.write_text(json.dumps({"numStartups": 3, "mcpServers": {}}), encoding="utf-8")
            onboarding.wire_client_config(
                cfg, vault_dir=str(Path(tmp) / "vault"), target="claude-code"
            )
            data = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertEqual(data["numStartups"], 3)
            self.assertEqual(data["mcpServers"]["elesync"]["type"], "stdio")


class TestConnectCli(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name) / "vault"
        self.cfg_path = Path(self.tmp.name) / "elesync-config.json"
        patcher = mock.patch("elesync.config.config_path", return_value=self.cfg_path)
        self.addCleanup(patcher.stop)
        patcher.start()

    def _run(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli.main(["--vault", str(self.vault), *argv])
        return rc, out.getvalue(), err.getvalue()

    def test_connect_cursor_writes_config_and_prints_next_steps(self) -> None:
        config_path = Path(self.tmp.name) / "cursor-mcp.json"
        rc, out, err = self._run(["connect", "cursor", "--config-path", str(config_path)])
        self.assertEqual(rc, 0, err)
        self.assertTrue(config_path.exists())
        self.assertIn("Added MCP server 'elesync'", out)
        self.assertIn("Restart Cursor", out)
        self.assertIn(str(self.vault), out)

    def test_connect_dry_run_leaves_existing_config_untouched(self) -> None:
        config_path = Path(self.tmp.name) / "mcp.json"
        original = {"mcpServers": {"other": {"command": "keep-me"}}}
        config_path.write_text(json.dumps(original), encoding="utf-8")
        rc, out, err = self._run(
            ["connect", "windsurf", "--config-path", str(config_path), "--dry-run"]
        )
        self.assertEqual(rc, 0, err)
        self.assertIn("Dry run", out)
        self.assertEqual(json.loads(config_path.read_text(encoding="utf-8")), original)
        self.assertEqual(list(Path(self.tmp.name).glob("*.bak")), [])
        self.assertIn("keep-me", out)
        self.assertIn("elesync", out)

    def test_connect_is_idempotent_and_keeps_other_servers(self) -> None:
        config_path = Path(self.tmp.name) / "mcp.json"
        config_path.write_text(
            json.dumps({"mcpServers": {"other": {"command": "other"}}}),
            encoding="utf-8",
        )
        rc1, _out1, err1 = self._run(["connect", "claude-code", "--config-path", str(config_path)])
        rc2, out2, err2 = self._run(["connect", "claude-code", "--config-path", str(config_path)])
        self.assertEqual(rc1, 0, err1)
        self.assertEqual(rc2, 0, err2)
        self.assertIn("Updated existing MCP server 'elesync'", out2)
        data = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertIn("other", data["mcpServers"])
        self.assertEqual(sorted(data["mcpServers"]), ["elesync", "other"])
        backups = list(Path(self.tmp.name).glob("mcp.json.*.bak"))
        self.assertGreaterEqual(len(backups), 2)
