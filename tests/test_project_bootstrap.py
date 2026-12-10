import json
import tempfile
import unittest

from elesync.models import MemoryItem, _now
from elesync.service import MemoryService
from elesync.store import MemoryStore


class TestProjectBootstrap(unittest.TestCase):
    def setUp(self):
        vault = tempfile.TemporaryDirectory()
        self.addCleanup(vault.cleanup)
        self.store = MemoryStore(vault.name)
        self.addCleanup(self.store.close)
        self.project = self.store.create_project("Pilot", "Shared project purpose")["id"]
        self.service = MemoryService(
            self.store,
            grant=frozenset(),
            project_id=self.project,
            readonly=True,
            project_read_conversations=False,
        )

    def save_memory(self, content, **fields):
        item = MemoryItem(content=content, **fields)
        self.store.upsert(item)
        self.store.add_to_project(self.project, item.id)
        return item.id

    def test_readonly_snapshot_respects_visibility_and_does_not_count_hidden_records(self):
        current = self.save_memory("Current fact", type="fact")
        superseded = self.save_memory("Old fact", type="fact")
        self.store.supersede(superseded, current, _now())
        initial = self.service.project_bootstrap(self.project)
        self.save_memory("Restricted fact", scopes=["legal"])
        self.save_memory("Restricted transcript", type="conversation")
        snapshot = self.service.project_bootstrap(self.project)
        self.assertEqual(snapshot, initial)
        self.assertEqual(
            [row["id"] for row in snapshot["sections"]["memories"]["items"]], [current]
        )
        self.assertEqual(snapshot["sections"]["memories"]["omitted"], 0)

    def test_denies_other_projects_and_connections_without_read(self):
        other = self.store.create_project("Other")["id"]
        with self.assertRaises(ValueError):
            self.service.project_bootstrap(other)
        denied = MemoryService(self.store, project_id=self.project, project_read=False)
        with self.assertRaises(PermissionError):
            denied.project_bootstrap(self.project)

    def test_legacy_decisions_have_unknown_approval_and_keep_ids_when_clipped(self):
        document = self.store.save_project_document(self.project, "A" * 800, "B" * 900, "decision")
        before = self.service.project_bootstrap(self.project)
        decision = before["sections"]["decisions"]["items"][0]
        self.assertEqual(decision["approval"], "unknown")
        self.assertEqual(decision["id"], document["id"])
        self.assertTrue(decision["truncated"])
        self.assertNotIn("B" * 900, json.dumps(before))
        self.store.update_project_document(
            document["id"], document["title"], "B" * 899 + "C", "decision"
        )
        self.assertNotEqual(
            before["revision"], self.service.project_bootstrap(self.project)["revision"]
        )

    def test_open_tasks_have_stable_order_and_report_omissions(self):
        for number in range(8):
            self.store.save_project_document(self.project, f"Task {number}", "Description", "task")
        done = self.store.save_project_document(self.project, "Finished", "Description", "task")
        self.store.complete_project_task(self.project, done["id"])
        snapshot = self.service.project_bootstrap(self.project)
        self.assertEqual(snapshot, self.service.project_bootstrap(self.project))
        tasks = snapshot["sections"]["open_tasks"]
        self.assertEqual(len(tasks["items"]), 5)
        self.assertEqual(tasks["omitted"], 3)
        self.assertNotIn(done["id"], json.dumps(snapshot))
        self.store.restore_projects(
            {
                "format_version": self.store.project_snapshot()["format_version"],
                "documents": [
                    {
                        "id": "x" * 100_000,
                        "project_id": self.project,
                        "kind": "decision",
                        "title": "Imported decision",
                        "body": "Reference",
                    }
                ],
            }
        )
        snapshot = self.service.project_bootstrap(self.project)
        self.assertLessEqual(len(json.dumps(snapshot)), 100_000)
        self.assertEqual(snapshot["sections"]["decisions"], {"items": [], "omitted": 1})
