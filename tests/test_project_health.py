import unittest
from datetime import date

from elesync.project_health import ProjectReadFailures, project_health_summary


class TestProjectHealth(unittest.TestCase):
    def test_findings_report_missing_instructions_and_overdue_governed_reviews(self):
        findings = project_health_summary(
            project_id="pilot",
            has_purpose=False,
            documents=[
                {
                    "id": "job",
                    "title": "Release check",
                    "review": {
                        "state": "approved",
                        "definition": {"kind": "job", "review_by": "2026-12-01"},
                    },
                },
                {"id": "pending", "title": "New review", "review": {"state": "proposed"}},
            ],
            conflicts=[["memory-a", "memory-b"]],
            checkpoints=[
                {
                    "id": "handoff",
                    "title": "Release",
                    "stale": True,
                    "remaining": ["Test the package"],
                    "blockers": [],
                }
            ],
            failures={"handoff_unavailable": 3},
            today=date(2026, 12, 10),
        )
        self.assertEqual(findings["project_id"], "pilot")
        self.assertEqual(findings["status"], "needs_review")
        self.assertEqual(
            {row["code"] for row in findings["findings"]},
            {
                "missing_purpose",
                "missing_sop",
                "overdue_review",
                "pending_proposal",
                "memory_conflict",
                "open_handoff",
                "stale_handoff",
                "handoff_unavailable",
            },
        )

    def test_lookup_failures_expire_and_do_not_mix_audiences(self):
        now = [0]
        counters = ProjectReadFailures(clock=lambda: now[0], ttl_seconds=20)
        counters.record(("project", "scope-a"), "handoff_unavailable")
        counters.record(("project", "scope-a"), "handoff_unavailable")
        self.assertEqual(counters.counts(("project", "scope-a")), {"handoff_unavailable": 2})
        self.assertEqual(counters.counts(("project", "scope-b")), {})
        now[0] = 21
        self.assertEqual(counters.counts(("project", "scope-a")), {})


class TestProjectBrainIntegration(unittest.TestCase):
    def setUp(self):
        import tempfile

        from elesync.service import MemoryService
        from elesync.store import MemoryStore

        vault = tempfile.TemporaryDirectory()
        self.addCleanup(vault.cleanup)
        self.store = MemoryStore(vault.name)
        self.addCleanup(self.store.close)
        self.id = self.store.create_project("Local pilot", "Check release readiness")["id"]
        self.agent = MemoryService(self.store, reader_id="synthetic-agent")

    def test_scoped_delta_cannot_replay_another_reader_cursor(self):
        from elesync.models import MemoryItem
        from elesync.service import MemoryService

        scoped = MemoryService(self.store, reader_id="synthetic-agent", grant=frozenset())
        other = MemoryService(self.store, reader_id="other-synthetic-agent")
        restricted = MemoryItem(content="Private fixture", scopes=["internal"])
        self.store.upsert(restricted)
        self.store.add_to_project(self.id, restricted.id)
        start = self.agent.project_delta(self.id)
        self.assertIn(
            restricted.id, [row["id"] for row in start["snapshot"]["sections"]["memories"]["items"]]
        )
        self.assertTrue(other.project_delta(self.id, start["cursor"])["reset"])
        reset = scoped.project_delta(self.id, start["cursor"])
        self.assertTrue(reset["reset"])
        self.assertEqual(reset["snapshot"]["sections"]["memories"]["items"], [])
        self.store.remove_from_project(self.id, restricted.id)
        changed = self.agent.project_delta(self.id, start["cursor"])
        self.assertFalse(changed["reset"])
        self.assertEqual(changed["sections"]["memories"]["removed"], [restricted.id])
        self.assertEqual(
            self.agent.project_delta(self.id, changed["cursor"])["sections"],
            {},
        )

    def test_run_id_is_bound_to_one_outcome_even_after_rejection(self):
        from concurrent.futures import ThreadPoolExecutor

        from elesync.store_projects import DecisionReviewConflict
        from tests.test_governed_definitions import JOB

        job = self.agent.propose_project_definition(
            self.id, "job", "pilot", "Pilot", "Run tests", "Report", JOB
        )
        self.store.review_project_decision(self.id, job["id"], "approve", actor="admin")

        def submit(outcome):
            return self.agent.propose_job_run(self.id, job["id"], "one", outcome, "Report")

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, retry = pool.map(submit, ["passed", "passed"])
        self.assertEqual(first["id"], retry["id"])
        with self.assertRaises(DecisionReviewConflict):
            submit("changed")
        self.store.review_project_decision(self.id, first["id"], "reject", actor=JOB["signoff_by"])
        self.assertEqual(submit("passed")["review"]["state"], "rejected")
        with self.assertRaises(DecisionReviewConflict):
            submit("corrected")

    def test_job_run_signoff_is_linked_and_requires_the_named_admin(self):
        job = self.agent.propose_project_definition(
            self.id,
            "job",
            "release-check",
            "Release readiness",
            "Review the local test results.",
            "Fixture report",
            {
                "owner": "Release operator",
                "steps": ["Check the result"],
                "checks": ["Record failures"],
                "review_by": "2030-01-01",
                "cadence": "Per release",
                "trigger": "Build complete",
                "tools": ["EleSync"],
                "signoff_by": "release-admin",
            },
        )
        with self.assertRaises(ValueError):
            self.agent.propose_job_run(
                self.id, job["id"], "candidate-1", "All checks passed.", "Report"
            )
        self.store.review_project_decision(self.id, job["id"], "approve", actor="setup-admin")
        run = self.agent.propose_job_run(
            self.id, job["id"], "candidate-1", "All checks passed.", "Report"
        )
        with self.assertRaises(PermissionError):
            self.store.review_project_decision(self.id, run["id"], "approve", actor="other-admin")
        approved = self.store.review_project_decision(
            self.id, run["id"], "approve", actor="release-admin"
        )
        self.assertEqual(approved["review"]["job_run"]["job_id"], job["id"])
        self.assertEqual(approved["review"]["reviewed_by"], "release-admin")
        snapshot = self.agent.project_bootstrap(self.id)
        self.assertEqual(
            snapshot["sections"]["decisions"]["items"][0]["job_run"]["id"], "candidate-1"
        )

    def test_pilot_definitions_surface_after_admin_review(self):
        from elesync.service import MemoryService

        common = {
            "owner": "Release operator",
            "steps": ["Read the project briefing"],
            "checks": ["Record the test summary"],
            "review_by": "2000-01-01",
        }
        procedure = self.agent.propose_project_definition(
            self.id,
            "sop",
            "review-process",
            "Review a release checklist",
            "Keep approvals attached to evidence.",
            "Pilot report",
            common,
        )
        job = self.agent.propose_project_definition(
            self.id,
            "job",
            "release-check",
            "Release readiness",
            "Confirm the current candidate before drafting a report.",
            "Pilot report",
            {
                **common,
                "cadence": "Per release",
                "trigger": "Candidate built",
                "tools": ["EleSync"],
                "signoff_by": "release-reviewer",
            },
        )
        initial = self.agent.project_bootstrap(self.id)
        self.assertEqual(initial["sections"]["jobs"]["items"], [])
        self.assertIn(job["id"], [row["id"] for row in initial["sections"]["proposals"]["items"]])
        for record in (procedure, job):
            self.store.review_project_decision(
                self.id, record["id"], "approve", actor="Release reviewer"
            )
        briefing = self.agent.project_bootstrap(self.id)
        (approved,) = briefing["sections"]["jobs"]["items"]
        self.assertEqual(approved["id"], job["id"])
        detail = self.agent.project_definition(self.id, job["id"])
        self.assertEqual(detail["review"]["definition"]["signoff_by"], "release-reviewer")
        self.assertEqual(detail["review"]["reviewed_by"], "Release reviewer")
        health = self.agent.project_health(self.id)
        self.assertEqual({row["code"] for row in health["findings"]}, {"overdue_review"})
        with self.assertRaises(PermissionError):
            self.agent.resume_handoff_checkpoint(self.id, "missing")
        self.assertIn(
            "handoff_unavailable",
            {row["code"] for row in self.agent.project_health(self.id)["findings"]},
        )
        other = MemoryService(self.store, reader_id="other-reader")
        self.assertNotIn(
            "handoff_unavailable",
            {row["code"] for row in other.project_health(self.id)["findings"]},
        )
