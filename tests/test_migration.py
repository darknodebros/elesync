"""Upgrade a real plaintext vault and simulate failed publication and resumption."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from elesync import crypto, first_run, migration, templates
from elesync.models import MemoryItem
from elesync.store import MemoryStore

PASSWORD = "disposable-password-459"
MARKER = "MIGRATE-WITHOUT-PLAINTEXT-74259"


class MigrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "vault"
        with MemoryStore(self.root) as store:
            item = MemoryItem(content=MARKER)
            store.upsert(item)
            self.project = store.create_project("Private", MARKER)["id"]
            store.add_to_project(self.project, item.id)
        self.note = next((self.root / "notes").glob("*.md"))
        templates.save(self.root, templates.Template(name="custom", body=MARKER))
        (self.root / "audit.jsonl").write_text(MARKER)
        (self.root / "backups").mkdir()
        (self.root / "backups" / "old.eleb").write_text(MARKER)
        self.assertTrue(first_run.needs_setup(self.root))

    def upgrade(self):
        return first_run._setup(self.root, "test", PASSWORD, PASSWORD, lambda code: code)

    def verify(self, key):
        self.assertFalse(first_run.needs_setup(self.root))
        for root in (self.root, self.root / migration.BACKUP):
            with MemoryStore(root, key=key) as store:
                self.assertEqual(store.project_memories(self.project)[0].content, MARKER)
                self.assertEqual(templates.get(root, "custom", key=key).body, MARKER)
            self.assertFalse(list(root.glob("index.db*")))
        for file in self.root.parent.rglob("*"):
            if file.is_file():
                self.assertNotIn(MARKER.encode(), file.read_bytes(), str(file))

    def test_owner_upgrade(self):
        self.verify(self.upgrade())

    def test_corrupt_backup_preserves_source(self):
        original = migration._verify

        def damaged(folder, password, source):
            next((folder / "notes").glob("*.enc")).write_bytes(b"damaged")
            return original(folder, password, source)

        from nacl.exceptions import CryptoError

        with patch.object(migration, "_verify", damaged), self.assertRaises(CryptoError):
            self.upgrade()
        self.assertIn(MARKER, self.note.read_text())
        self.assertFalse(crypto.is_encrypted(self.root))

    def test_resume_after_plaintext_deletion(self):
        original = Path.unlink

        def interrupt(path, *args, **kwargs):
            result = original(path, *args, **kwargs)
            if path == self.note:
                raise InterruptedError()
            return result

        with patch.object(Path, "unlink", interrupt), self.assertRaises(InterruptedError):
            self.upgrade()
        self.assertTrue(first_run.needs_setup(self.root))
        with self.assertRaises(PermissionError):
            MemoryStore(self.root)
        with self.assertRaises(PermissionError):
            migration.migrate(self.root, "wrong password")
        self.verify(migration.migrate(self.root, PASSWORD))

    def test_unknown_data_is_not_removed(self):
        extra = self.root / "unrecognized"
        extra.write_text(MARKER)
        with self.assertRaises(ValueError):
            self.upgrade()
        self.assertEqual(extra.read_text(), MARKER)
        self.assertTrue(self.note.exists())

    def test_existing_admin_required_and_short_password_can_be_replaced(self):
        from elesync.web_auth import UserManager

        login = UserManager(self.root / ".web_auth")
        login.add_user("admin", "old-login-1")
        with self.assertRaises(PermissionError):
            self.upgrade()
        self.assertTrue(self.note.exists())
        key = first_run._setup(
            self.root, "admin", PASSWORD, PASSWORD, lambda c: c, previous="old-login-1"
        )
        self.verify(key)
        self.assertTrue(UserManager(self.root / ".web_auth").authenticate("admin", PASSWORD))

    def test_denies_noninteractive_access(self):
        from elesync import cli, mcp_server

        with patch("sys.stdin.isatty", return_value=False):
            self.assertNotEqual(cli.main(["--vault", str(self.root), "search", MARKER]), 0)
        if mcp_server.FastMCP:
            with (
                patch.dict("os.environ", {}, clear=True),
                self.assertRaisesRegex(RuntimeError, "ele web"),
            ):
                mcp_server.build_server(str(self.root))
        self.assertTrue(self.note.exists())

    def test_changed_source_aborts_without_overwrite(self):
        original = migration._verify

        def change(folder, password, source):
            key, inventory = original(folder, password, source)
            self.note.write_text("changed")
            return key, inventory

        with (
            patch.object(migration, "_verify", change),
            self.assertRaisesRegex(ValueError, "changed"),
        ):
            self.upgrade()
        self.assertEqual(self.note.read_text(), "changed")
        self.assertTrue(first_run.needs_setup(self.root))

    def test_cancel_keeps_originals(self):
        with (
            patch("tkinter.Tk"),
            patch("tkinter.messagebox.askokcancel", return_value=False),
            self.assertRaises(InterruptedError),
        ):
            first_run.desktop_key(self.root, create=True)
        self.assertTrue(self.note.exists())
        self.assertFalse(crypto.is_encrypted(self.root))

    def test_index_only_memory_blocks_cleanup(self):
        self.note.unlink()
        with self.assertRaisesRegex(ValueError, "index contains"):
            self.upgrade()
        self.assertTrue((self.root / "index.db").exists())
        self.assertFalse(crypto.is_encrypted(self.root))
