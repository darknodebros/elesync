"""Guards for the macOS/Homebrew and Docker distribution files."""

from __future__ import annotations

import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_write_sha256sums():
    path = ROOT / "scripts" / "write_sha256sums.py"
    spec = importlib.util.spec_from_file_location("_test_distribution_write_sha256sums", path)
    assert spec and spec.loader, f"could not load {path}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestHomebrewFormula(unittest.TestCase):
    def test_formula_template_installs_release_binaries(self) -> None:
        formula = (ROOT / "packaging" / "homebrew" / "elesync.rb").read_text(encoding="utf-8")
        self.assertIn("class Elesync < Formula", formula)
        self.assertIn("ele-macos", formula)
        self.assertIn("ele-linux", formula)
        self.assertIn('bin.install binary => "ele"', formula)
        self.assertIn("Apache-2.0", formula)
        releasing = (ROOT / "RELEASING.md").read_text(encoding="utf-8")
        self.assertIn("brew install elesync", releasing)
        self.assertIn("packaging/homebrew/elesync.rb", releasing)


class TestDockerSelfHost(unittest.TestCase):
    def test_compose_keeps_dashboard_on_loopback_with_persistent_vault(self) -> None:
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("127.0.0.1:${ELESYNC_PORT:-7477}:7477", compose)
        self.assertIn("elesync-vault:/vault", compose)
        self.assertIn("ELESYNC_WEB_PASSWORD", compose)
        self.assertNotIn("0.0.0.0:7477", compose)

        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("EXPOSE 7477", dockerfile)
        self.assertIn("ELESYNC_DIR=/vault", dockerfile)
        self.assertIn("docker-entrypoint.sh", dockerfile)

        entrypoint = (ROOT / "scripts" / "docker-entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn("--host 0.0.0.0", entrypoint)
        self.assertIn("--allow-insecure-network", entrypoint)
        self.assertIn("ELESYNC_WEB_PASSWORD", entrypoint)
        self.assertIn("web adduser", entrypoint)

        dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
        self.assertIn("EleSyncVault", dockerignore)
        self.assertIn(".git", dockerignore)

    def test_docs_describe_the_compose_quickstart(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        setup = (ROOT / "SETUP.md").read_text(encoding="utf-8")
        for text in (readme, setup):
            self.assertIn("docker compose up --build", text)
            self.assertIn("ELESYNC_WEB_PASSWORD", text)
            self.assertIn("127.0.0.1:7477", text)


class TestPortableChecksums(unittest.TestCase):
    def test_write_sha256sums_matches_hashlib(self) -> None:
        write_sha256sums = _load_write_sha256sums()

        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            payload = directory / "ele-macos"
            payload.write_bytes(b"standalone-macos-cli")
            (directory / "notes.txt").write_text("skip-me", encoding="utf-8")
            status = write_sha256sums.main(
                ["--dir", str(directory), "--output", "SHA256SUMS", "--glob", "ele-*"]
            )
            self.assertEqual(status, 0)
            digest = hashlib.sha256(b"standalone-macos-cli").hexdigest()
            self.assertEqual(
                (directory / "SHA256SUMS").read_text(encoding="utf-8"),
                f"{digest}  ele-macos\n",
            )


if __name__ == "__main__":
    unittest.main()
