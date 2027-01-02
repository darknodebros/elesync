"""`ele sync` keeps local-only files out of a vault synced with git."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from elesync.cli import _ensure_vault_gitignore


class TestVaultGitignore(unittest.TestCase):
    def test_new_gitignore_lists_index_and_lock_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _ensure_vault_gitignore(Path(tmp))
            lines = (Path(tmp) / ".gitignore").read_text(encoding="utf-8").splitlines()
            for name in ("index.db", ".project-write.lock", ".oauth.lock", ".vault-use.db"):
                self.assertIn(name, lines)

    def test_existing_entries_are_kept_and_not_repeated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gitignore = Path(tmp) / ".gitignore"
            gitignore.write_text("drafts/\nindex.db", encoding="utf-8")  # no final newline
            _ensure_vault_gitignore(Path(tmp))
            _ensure_vault_gitignore(Path(tmp))
            lines = gitignore.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[:2], ["drafts/", "index.db"])
            self.assertEqual(lines.count("index.db"), 1)
            self.assertEqual(lines.count(".project-write.lock"), 1)
            self.assertEqual(lines.count(".oauth.lock"), 1)
            self.assertEqual(lines.count(".vault-use.db"), 1)


if __name__ == "__main__":
    unittest.main()
