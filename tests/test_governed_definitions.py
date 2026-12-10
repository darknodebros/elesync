import hashlib
import json
import tempfile
import unittest

from elesync.store import MemoryStore
from elesync.store_projects import DecisionReviewConflict

SOP = {
    "owner": "Support lead",
    "steps": ["Open the incident log", "Record the resolution"],
    "checks": ["Confirm the incident is resolved"],
    "review_by": "2031-02-19",
}
JOB = {
    **SOP,
    "cadence": "Weekly",
    "trigger": "Monday at 10:00 Europe/Madrid",
    "tools": ["Issue tracker"],
    "signoff_by": "support-manager",
}


class TestDefinitionValidation(unittest.TestCase):
    def test_strips_surrounding_whitespace_and_keeps_list_order(self):
        from elesync.governed_definitions import normalize_definition

        raw = {
            **SOP,
            "owner": "  Support lead ",
            "steps": [" Open the incident log ", SOP["steps"][1]],
        }
        self.assertEqual(normalize_definition("sop", raw), SOP)
        self.assertEqual(normalize_definition("job", {**JOB, "tools": []}), {**JOB, "tools": []})

    def test_rejects_bad_dates_wrong_types_and_unknown_or_unsafe_fields(self):
        from elesync.governed_definitions import normalize_definition

        for definition in (
            {**JOB, "signoff_by": " "},
            {key: value for key, value in JOB.items() if key != "signoff_by"},
            {**JOB, "owner": {"name": "Support lead"}},
            {**JOB, "steps": ["Review issues", False]},
            {**JOB, "steps": []},
            {**JOB, "checks": "Confirm resolution"},
            {**JOB, "tools": tuple(JOB["tools"])},
            {**JOB, "checks": ["Verify the issue"] * 21},
            {**JOB, "steps": ["a" * 501]},
            {**JOB, "review_by": "2031-02-29"},
            {**JOB, "review_by": "20310219"},
            {**JOB, "review_by": "2031-02-19T10:00:00Z"},
            {**JOB, "owner": "x\x00y"},
            {**JOB, "execute": True},
        ):
            with self.subTest(definition=definition), self.assertRaises(ValueError):
                normalize_definition("job", definition)
        for kind, definition in (("unknown", SOP), ("job", None), ("sop", JOB)):
            with self.subTest(kind=kind, definition=definition), self.assertRaises(ValueError):
                normalize_definition(kind, definition)


class TestDefinitionReview(unittest.TestCase):
    def setUp(self):
        vault = tempfile.TemporaryDirectory()
        self.addCleanup(vault.cleanup)
        self.store = MemoryStore(vault.name)
        self.addCleanup(self.store.close)
        self.project_id = self.store.create_project("Support operations")["id"]

    def propose(self, definition=None, replaces="", *, store=None):
        return (store or self.store).propose_project_decision(
            self.project_id,
            "incident-triage",
            "Triage incidents",
            "Set the triage practice",
            "Support handbook",
            replaces,
            actor="Assistant",
            definition=definition,
        )

    def approve(self, document, *, store=None):
        return (store or self.store).review_project_decision(
            self.project_id,
            document["id"],
            "approve",
            actor="Dana",
        )

    def test_same_definition_reuses_proposal_and_different_definitions_remain_distinct(self):
        first = self.propose({"kind": "sop", **SOP})
        retry = self.propose({"kind": "sop", **SOP, "owner": " Support lead "})
        second = self.propose({"kind": "sop", **SOP, "owner": "Team lead"})
        decision = self.propose()
        self.assertEqual(first["id"], retry["id"])
        self.assertEqual(first["review"]["definition"], {"kind": "sop", **SOP})
        self.assertEqual(len({first["id"], second["id"], decision["id"]}), 3)
        self.assertNotIn("definition", decision["review"])
        approved = self.approve(first)
        self.assertEqual(approved["review"]["reviewed_by"], "Dana")
        self.assertEqual(approved["review"]["content_hash"], first["review"]["content_hash"])
        with self.assertRaises(DecisionReviewConflict):
            self.approve(decision)
        with self.assertRaises(ValueError):
            self.store.update_project_document(
                first["id"], "Updated", "Unauthorized update", "decision"
            )
        with self.assertRaises(ValueError):
            self.store.delete_project_document(first["id"])

    def test_definition_change_invalidates_review_in_restored_snapshot(self):
        proposal = self.propose({"kind": "job", **JOB})
        self.approve(proposal)
        snapshot = self.store.project_snapshot()
        row = snapshot["documents"][0]
        review = json.loads(row["review"])
        review["definition"]["steps"] = ["Close all outstanding issues"]
        row["review"] = json.dumps(review)
        with tempfile.TemporaryDirectory() as vault, MemoryStore(vault) as restored:
            restored.restore_projects(snapshot)
            self.assertEqual(
                restored.project_document(proposal["id"])["review"], {"state": "invalid"}
            )
            with self.assertRaises(DecisionReviewConflict):
                self.approve(proposal, store=restored)

    def test_replacement_preserves_kind_and_approval_history_after_restore(self):
        original = self.propose({"kind": "job", **JOB})
        self.approve(original)
        backup = self.store.project_snapshot()
        replacement_definition = {"kind": "job", **JOB, "cadence": "Monthly"}
        replacement = self.propose(replacement_definition, original["id"])
        self.approve(replacement)
        updated = self.store.project_snapshot()
        with tempfile.TemporaryDirectory() as vault, MemoryStore(vault) as restored:
            restored.restore_projects(backup)
            restored.restore_projects(updated)
            prior = restored.project_document(original["id"])["review"]
            self.assertEqual(
                (prior["state"], prior["superseded_by"]), ("superseded", replacement["id"])
            )
            current = restored.project_document(replacement["id"])["review"]
            self.assertEqual(
                (current["state"], current["definition"]), ("approved", replacement_definition)
            )
            for definition in (None, {"kind": "sop", **SOP}):
                with self.subTest(definition=definition), self.assertRaises(DecisionReviewConflict):
                    self.propose(definition, replacement["id"], store=restored)

    def test_job_or_sop_cannot_replace_ordinary_approved_decision(self):
        decision = self.propose()
        self.approve(decision)
        with tempfile.TemporaryDirectory() as vault, MemoryStore(vault) as restored:
            restored.restore_projects(self.store.project_snapshot())
            for definition in ({"kind": "job", **JOB}, {"kind": "sop", **SOP}):
                with self.subTest(definition=definition), self.assertRaises(DecisionReviewConflict):
                    self.propose(definition, decision["id"], store=restored)

    def test_ordinary_decision_hash_still_uses_original_review_fields(self):
        decision = self.propose()
        original_fields = [
            decision["id"],
            self.project_id,
            "Triage incidents",
            "Set the triage practice",
            "decision",
            "incident-triage",
            "Support handbook",
            "",
            "Assistant",
        ]
        self.assertEqual(
            decision["review"]["content_hash"],
            hashlib.sha256(json.dumps(original_fields).encode()).hexdigest(),
        )
