"""Format migration and recovery use only disposable synthetic vaults."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from elesync.models import MemoryItem
from elesync.service import MemoryService
from elesync.store import MemoryStore


class TestProjectWriterFence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.vault = Path(tmp.name)
        self.store = MemoryStore(self.vault)
        self.addCleanup(self.store.close)
        self.project = self.store.create_project("Pilot")["id"]
        self.manifest = self.vault / "projects.json"

    def checkpoint(self):
        return MemoryService(self.store).create_handoff_checkpoint(
            self.project, "Pilot", ["Checked"], [], [], [], request_id="retry"
        )

    def test_existing_v2_upgrades_and_downgrade_is_refused(self):
        self.assertEqual(self.store.project_snapshot()["format_version"], 2)
        checkpoint = self.checkpoint()
        with self.assertRaisesRegex(ValueError, "retained"):
            self.store.delete_project_document(checkpoint["id"])
        original = self.store.project_snapshot()
        self.assertEqual(original["format_version"], 3)
        legacy = json.dumps({**original, "format_version": 2})
        with tempfile.TemporaryDirectory() as vault:
            path = Path(vault) / "projects.json"
            path.write_text(legacy)
            with MemoryStore(vault) as upgraded:
                self.assertEqual(upgraded.project_snapshot(), original)
                self.assertEqual(json.loads(path.read_bytes()), original)
            path.write_text(legacy)
            with self.assertRaises(ValueError):
                MemoryStore(vault)
            self.assertEqual(path.read_text(), legacy)

    def test_failure_before_publication_keeps_original_and_allows_retry(self):
        before = self.manifest.read_bytes()
        with (
            patch.object(self.store, "_publish_project_manifest", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            self.checkpoint()
        self.assertEqual(self.manifest.read_bytes(), before)
        self.assertFalse(self.store.project_handoff_checkpoints(self.project))
        self.assertEqual(self.checkpoint(), self.checkpoint())

    def test_journal_recovery_preserves_both_markers_and_checkpoint(self):
        checkpoint = self.checkpoint()
        markers = {
            path: path.read_bytes()
            for path in self.vault.glob(".project-write.*")
            if path.suffix != ".lock"
        }
        self.assertEqual(len(markers), 2)
        item = MemoryItem(content="Interrupted synthetic save")
        with self.store.project_write_lock():
            self.store._begin_project_write(item, self.project)
            self.store.upsert_status(item)
        with MemoryStore(self.vault) as recovered:
            self.assertIsNone(recovered.get(item.id))
            self.assertFalse(recovered._project_journal_path().exists())
            self.assertEqual(
                MemoryService(recovered).resume_handoff_checkpoint(self.project, checkpoint["id"])[
                    "checkpoint"
                ],
                checkpoint,
            )
            for path, data in markers.items():
                self.assertEqual(path.read_bytes(), data)

    def test_future_manifest_cannot_be_overwritten(self):
        before = json.dumps({"format_version": 999})
        self.manifest.write_text(before)
        with self.assertRaises(ValueError):
            self.store.create_project("Blocked")
        with self.assertRaises(ValueError):
            MemoryStore(self.vault)
        self.assertEqual(self.manifest.read_text(), before)

    def test_backup_failure_rolls_back_managed_import(self):
        checkpoint = self.checkpoint()
        snapshot = self.store.project_snapshot()
        with tempfile.TemporaryDirectory() as vault, MemoryStore(vault) as restored:
            with (
                patch.object(restored, "_publish_project_manifest", side_effect=OSError),
                self.assertRaises(OSError),
            ):
                restored.restore_projects(snapshot)
            self.assertEqual(restored.projects(), [])
            restored.restore_projects(snapshot)
            self.assertEqual(restored.project_snapshot(), snapshot)
            restored.db.execute("UPDATE project_documents SET checkpoint = NULL")
            restored.db.commit()
            with MemoryStore(vault) as reopened:
                self.assertEqual(
                    reopened.project_handoff_checkpoints(self.project)[0]["id"], checkpoint["id"]
                )

    def test_encryption_conversion_keeps_protection(self):
        from elesync import crypto
        from tests.test_encryption import _key, _run

        if not crypto.available():
            self.skipTest("PyNaCl not installed")
        self.store.upsert(MemoryItem(content="Synthetic note"))
        self.checkpoint()
        expected = self.store.project_snapshot()
        self.store.close()
        args = ["--vault", str(self.vault)]
        password = "disposable-passphrase"
        self.assertEqual(_run([*args, "encrypt"], password), 0)
        self.assertFalse(self.manifest.exists())
        with MemoryStore(self.vault, key=_key(self.vault, password)) as encrypted:
            self.assertEqual(expected, encrypted.project_snapshot())
            self.assertNotIn(b"Checked", encrypted._projects_path().read_bytes())
        self.assertEqual(_run([*args, "decrypt"], password), 0)
        self.assertEqual(json.loads(self.manifest.read_bytes()), expected)
