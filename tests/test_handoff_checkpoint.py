import json
import tempfile
import unittest
from unittest import mock

from elesync.models import MemoryItem
from elesync.service import MemoryService
from elesync.store import MemoryStore


class TestHandoffCheckpoint(unittest.TestCase):
    def setUp(self):
        vault = tempfile.TemporaryDirectory()
        self.addCleanup(vault.cleanup)
        self.store = MemoryStore(vault.name)
        self.addCleanup(self.store.close)
        self.project = self.store.create_project("Release planning")["id"]
        self.task = self.store.save_project_document(
            self.project, "Test release", "Run checks", "task"
        )
        self.evidence = MemoryItem(content="Verified fixture", scopes=["release"])
        self.store.upsert(self.evidence)
        self.store.add_to_project(self.project, self.evidence.id)
        self.agent = MemoryService(
            self.store,
            project_id=self.project,
            grant=frozenset({"release"}),
            project_read_conversations=False,
        )

    def save_checkpoint(self):
        return self.agent.create_handoff_checkpoint(
            self.project,
            "Qualification checkpoint",
            ["Ran smoke tests"],
            ["Check mobile"],
            ["Waiting for device"],
            [self.evidence.id],
            self.task["id"],
            "attempt-123",
        )

    def test_acknowledgement_is_durable_and_removes_only_the_active_reminder(self):
        checkpoint = self.save_checkpoint()
        initial = self.agent.project_delta(self.project)
        with (
            mock.patch.object(self.store, "_write_projects_manifest_unsafe", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            self.store.mark_handoff_handled(self.project, checkpoint["id"], actor="admin")
        self.assertIsNone(
            self.agent.resume_handoff_checkpoint(self.project, checkpoint["id"])["handled"]
        )
        result = self.store.mark_handoff_handled(self.project, checkpoint["id"], actor="admin")
        self.assertEqual(
            self.store.mark_handoff_handled(self.project, checkpoint["id"], actor="other"), result
        )
        self.assertEqual(self.save_checkpoint(), checkpoint)
        delta = self.agent.project_delta(self.project, initial["cursor"])
        self.assertEqual(delta["sections"]["checkpoints"]["removed"], [checkpoint["id"]])
        self.assertEqual(delta["context_revision"], initial["snapshot"]["context_revision"])
        self.assertEqual(self.store.project_document(self.task["id"])["status"], "open")
        self.assertEqual(
            self.agent.project_health(self.project)["coverage"]["checkpoints_checked"], 0
        )
        with tempfile.TemporaryDirectory() as vault, MemoryStore(vault) as restored:
            restored.upsert(self.evidence)
            restored.restore_projects(self.store.project_snapshot())
            events = [
                row
                for row in restored.project_timeline(self.project)
                if row["type"] == "handoff_handled"
            ]
            self.assertEqual(len(events), 1)
            resumed = MemoryService(restored).resume_handoff_checkpoint(
                self.project, checkpoint["id"]
            )
            self.assertEqual(resumed["handled"], result)
            self.assertEqual(resumed["checkpoint"], checkpoint)
            with self.assertRaises(PermissionError):
                MemoryService(restored, grant=frozenset()).resume_handoff_checkpoint(
                    self.project, checkpoint["id"]
                )

    def test_resume_reports_project_changes_and_request_replay_keeps_one_checkpoint(self):
        checkpoint = self.save_checkpoint()
        self.assertEqual(self.save_checkpoint()["id"], checkpoint["id"])
        target = self.agent.resume_handoff_checkpoint(self.project, checkpoint["id"])
        self.assertFalse(target["stale"])
        self.assertEqual(target["checkpoint"]["remaining"], ["Check mobile"])
        self.assertEqual(target["checkpoint"]["evidence_ids"], [self.evidence.id])
        self.store.complete_project_task(self.project, self.task["id"])
        target = self.agent.resume_handoff_checkpoint(self.project, checkpoint["id"])
        self.assertTrue(target["stale"])
        self.assertNotEqual(target["context_revision"], target["checkpoint"]["base_revision"])
        with self.assertRaisesRegex(ValueError, "context changed"):
            self.agent.create_handoff_checkpoint(
                self.project,
                "Stale work",
                [],
                ["Run checks"],
                [],
                [],
                base_revision=checkpoint["base_revision"],
            )
        fresh = self.agent.create_handoff_checkpoint(
            self.project,
            "Evidence on completed task",
            [],
            ["Review"],
            [],
            [self.task["id"]],
            self.task["id"],
        )
        self.store.update_project_document(
            self.task["id"], "Test release", "Updated record", "task"
        )
        resumed = self.agent.resume_handoff_checkpoint(self.project, fresh["id"])
        self.assertEqual(resumed["context_revision"], fresh["base_revision"])
        self.assertTrue(resumed["stale"])
        self.assertEqual(self.save_checkpoint()["id"], checkpoint["id"])
        self.assertEqual(
            len(
                [
                    d
                    for d in self.store.project_documents(self.project)
                    if d.get("structured_handoff")
                ]
            ),
            2,
        )

    def test_narrower_client_cannot_recover_payload_from_other_project_reads(self):
        scoped = MemoryService(self.store, grant=frozenset({"release"}))
        before = scoped.list_projects()
        self.assertEqual(self.store.project(self.project)["document_count"], 1)
        checkpoint = self.save_checkpoint()
        self.assertEqual(scoped.list_projects(), before)
        restricted = MemoryService(
            self.store, project_id=self.project, grant=frozenset(), project_read_conversations=False
        )
        with self.assertRaises(PermissionError):
            restricted.resume_handoff_checkpoint(self.project, checkpoint["id"])
        for response in (
            restricted.project_context(self.project),
            restricted.project_bootstrap(self.project),
            restricted.recall_project(self.project, "smoke tests"),
        ):
            self.assertNotIn("Ran smoke tests", json.dumps(response))
            self.assertNotIn("Qualification checkpoint", json.dumps(response))
        self.store.remove_from_project(self.project, self.evidence.id)
        with self.assertRaises(PermissionError):
            self.agent.resume_handoff_checkpoint(self.project, checkpoint["id"])

    def test_retry_recovers_checkpoint_published_before_transaction_failure(self):
        publish = self.store._write_projects_manifest_unsafe

        def publish_then_fail():
            publish()
            raise OSError("simulated failure after the manifest replacement")

        with (
            mock.patch.object(
                self.store,
                "_write_projects_manifest_unsafe",
                side_effect=publish_then_fail,
            ),
            self.assertRaises(OSError),
        ):
            self.save_checkpoint()
        manifest = json.loads(self.store._projects_path().read_bytes())
        (original_id,) = [row["id"] for row in manifest["documents"] if row.get("checkpoint")]
        self.assertEqual(self.save_checkpoint()["id"], original_id)
        self.assertEqual(
            self.agent.resume_handoff_checkpoint(
                self.project,
                original_id,
            )["checkpoint"]["remaining"],
            ["Check mobile"],
        )

    def test_checkpoint_round_trips_and_broader_view_keeps_originating_revision(self):
        checkpoint = self.save_checkpoint()
        hidden = MemoryItem(content="Private audit note", scopes=["audit"])
        self.store.upsert(hidden)
        self.store.add_to_project(self.project, hidden.id)
        with (
            tempfile.TemporaryDirectory() as restored_vault,
            MemoryStore(restored_vault) as restored,
        ):
            for item in (self.evidence, hidden):
                restored.upsert(item)
            restored.restore_projects(self.store.project_snapshot())
            dashboard = MemoryService(restored, readonly=True)
            result = dashboard.resume_handoff_checkpoint(self.project, checkpoint["id"])
            self.assertFalse(result["stale"])
            self.assertEqual(result["checkpoint"]["task_id"], self.task["id"])
