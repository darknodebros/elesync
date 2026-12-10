import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest import mock

from elesync.service import MemoryService
from elesync.store import MemoryStore
from elesync.store_projects import DecisionReviewConflict


class TestDecisionApproval(unittest.TestCase):
    def setUp(self):
        vault = tempfile.TemporaryDirectory()
        self.addCleanup(vault.cleanup)
        self.store = MemoryStore(vault.name)
        self.addCleanup(self.store.close)
        self.project = self.store.create_project("Release planning")["id"]
        self.agent = MemoryService(self.store, project_id=self.project)

    def propose(self, title, replaces=""):
        return self.agent.propose_decision(
            self.project, "release-date", title, "Reasons", "Issue #12", replaces
        )

    def test_competing_replacements_keep_the_winner_and_history(self):
        legacy = self.store.save_project_document(self.project, "Old note", "Context", "decision")
        original = self.propose("Friday")
        self.assertEqual(self.propose("Friday")["id"], original["id"])
        self.store.review_project_decision(self.project, original["id"], "approve", actor="Jack")
        choices = [self.propose(name, original["id"]) for name in ("Monday", "Tuesday")]

        def approve(choice):
            try:
                return self.store.review_project_decision(
                    self.project, choice["id"], "approve", actor="Jack"
                )
            except DecisionReviewConflict:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(approve, choices))
        (winner,) = [result for result in outcomes if result]
        self.assertEqual(approve(winner)["id"], winner["id"])
        sections = self.agent.project_bootstrap(self.project)["sections"]
        rows = sections["decisions"]["items"]
        self.assertEqual(
            [(row["id"], row["approval"]) for row in rows],
            [(winner["id"], "approved"), (legacy["id"], "unknown")],
        )
        self.assertEqual(rows[0]["reviewed_by"], "Jack")
        self.assertEqual(
            self.store.project_document(original["id"])["review"]["state"], "superseded"
        )
        with self.assertRaises(ValueError):
            self.store.delete_project_document(winner["id"])

    def test_failed_manifest_write_leaves_approval_and_predecessor_unchanged(self):
        existing = self.propose("Friday")
        self.store.review_project_decision(self.project, existing["id"], "approve", actor="Jack")
        proposal = self.propose("Monday", existing["id"])
        with mock.patch.object(self.store, "_write_projects_manifest_unsafe", side_effect=OSError):
            with self.assertRaises(OSError):
                self.store.review_project_decision(
                    self.project, proposal["id"], "approve", actor="Jack"
                )
        self.assertEqual(self.store.project_document(existing["id"])["review"]["state"], "approved")
        self.assertEqual(self.store.project_document(proposal["id"])["review"]["state"], "proposed")
        self.assertEqual(
            [event["type"] for event in self.store.project_timeline(self.project)].count(
                "decision_approved"
            ),
            1,
        )

    def test_forward_backup_restore_and_manifest_recovery_keep_one_current_approval(self):
        older = self.propose("Friday")
        self.store.review_project_decision(self.project, older["id"], "approve", actor="Jack")
        backup = self.store.project_snapshot()
        newer = self.propose("Monday", older["id"])
        pending = self.store.project_snapshot()
        self.store.review_project_decision(self.project, newer["id"], "approve", actor="Jack")
        latest = self.store.project_snapshot()

        with (
            tempfile.TemporaryDirectory() as restored_vault,
            MemoryStore(restored_vault) as restored,
        ):
            restored.restore_projects(backup)
            restored.restore_projects(latest)
            self.assertEqual(
                restored.project_document(older["id"])["review"]["state"], "superseded"
            )
            self.assertEqual(restored.project_document(newer["id"])["review"]["state"], "approved")

        with closing(sqlite3.connect(self.store.db_path)) as stale_index, stale_index:
            for document in pending["documents"]:
                stale_index.execute(
                    "UPDATE project_documents SET review = ? WHERE id = ?",
                    (document["review"], document["id"]),
                )
        with MemoryStore(self.store.vault_dir) as recovered:
            self.assertEqual(
                recovered.project_document(older["id"])["review"]["state"], "superseded"
            )
            self.assertEqual(recovered.project_document(newer["id"])["review"]["state"], "approved")

    def test_rejection_persists_and_readonly_agent_cannot_propose(self):
        with self.assertRaises(PermissionError):
            MemoryService(self.store, readonly=True).propose_decision(
                self.project, "release-date", "Friday", "Reasons", "Issue #12"
            )
        with self.assertRaises(PermissionError):
            MemoryService(self.store, project_id=self.project, project_read=False).propose_decision(
                self.project, "release-date", "Friday", "Reasons", "Issue #12"
            )
        proposed = self.propose("Friday")
        self.store.review_project_decision(self.project, proposed["id"], "reject", actor="Jack")
        with MemoryStore(self.store.vault_dir) as reopened:
            review = reopened.project_document(proposed["id"])["review"]
            self.assertEqual((review["state"], review["reviewed_by"]), ("rejected", "Jack"))
