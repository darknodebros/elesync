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

    def test_published_restore_is_complete_before_another_write(self):
        item = MemoryItem(content="Cited evidence")
        self.store.upsert(item)
        self.store.add_to_project(self.project, item.id)
        self.store.set_project_access(self.project, "claude", can_write=False)
        doc = self.store.save_project_document(self.project, "Report", "Details")
        step = MemoryService(self.store).create_handoff_checkpoint(
            self.project, "Check", ["Read"], [], [], [doc["id"], item.id]
        )
        snapshot = self.store.project_snapshot()
        for surviving in (False, True):
            with (
                self.subTest(surviving=surviving),
                tempfile.TemporaryDirectory() as vault,
                MemoryStore(vault) as target,
                MemoryStore(vault) as other,
            ):
                target.upsert(item)
                publish = target._publish_project_manifest

                def fail_after_publish(payload, publish=publish):
                    publish(payload)
                    raise OSError("simulated failure after manifest publication")

                with (
                    patch.object(
                        target, "_publish_project_manifest", side_effect=fail_after_publish
                    ),
                    self.assertRaises(OSError),
                ):
                    target.restore_projects(snapshot)
                writer = other if surviving else target
                self.assertEqual(writer.project_snapshot(), snapshot)
                writer.create_project("Unrelated")
                with MemoryStore(vault) as reopened:
                    self.assertFalse(
                        MemoryService(reopened).resume_handoff_checkpoint(self.project, step["id"])[
                            "stale"
                        ]
                    )
                    self.assertEqual(
                        reopened.project_access(self.project),
                        self.store.project_access(self.project),
                    )

    def test_inactive_projects_remain_inactive_after_reopen_and_import(self):
        self.store.update_project(self.project, "Pilot", status="paused")
        archived = self.store.create_project("Archive")["id"]
        self.store.update_project(archived, "Archive", status="archived")
        self.checkpoint()
        snapshot = self.store.project_snapshot()
        with (
            MemoryStore(self.vault) as reopened,
            tempfile.TemporaryDirectory() as vault,
            MemoryStore(vault) as restored,
        ):
            restored.restore_projects(snapshot)
            for store in (reopened, restored):
                self.assertEqual(store.project(self.project)["status"], "paused")
                self.assertEqual(store.project(archived)["status"], "archived")

    def test_intact_backup_repairs_only_matching_legacy_records(self):
        step = self.checkpoint()
        proposal = MemoryService(self.store).propose_decision(
            self.project, "candidate", "Choose", "Reasons", "Report"
        )
        self.store.review_project_decision(self.project, proposal["id"], "approve", actor="admin")
        original = self.store.project_snapshot()
        stripped = self.store.project_snapshot()
        stripped["format_version"] = 2
        for row in stripped["documents"]:
            row.pop("checkpoint")
            row.pop("review")
        with tempfile.TemporaryDirectory() as vault, MemoryStore(vault) as restored:
            restored.restore_projects(stripped)
            self.assertFalse(restored.project_handoff_checkpoints(self.project))
            restored.restore_projects(original)
            self.assertEqual(restored.project_snapshot(), original)
            with self.assertRaises(ValueError):
                restored.delete_project_document(step["id"])
        with tempfile.TemporaryDirectory() as vault, MemoryStore(vault) as changed:
            changed.restore_projects(stripped)
            changed.update_project_document(step["id"], "Local work", "Updated", "handoff")
            with self.assertRaisesRegex(ValueError, "conflict"):
                changed.restore_projects(original)
            self.assertEqual(changed.project_document(step["id"])["title"], "Local work")
