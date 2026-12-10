import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from elesync.briefing_delta import BriefingDeltaCache

AUDIENCE = ("project-1", "agent-1", frozenset({"legal"}), True)


def briefing(*rows, revision="rev-1", omitted=0):
    return {
        "schema_version": 1,
        "revision": revision,
        "context_revision": revision,
        "project": {"id": "project-1", "name": "Project"},
        "reading_order": ["decisions", "open_tasks"],
        "sections": {
            "decisions": {"items": [], "omitted": 0},
            "open_tasks": {"items": list(rows), "omitted": omitted},
        },
    }


class TestBriefingDeltaCache(unittest.TestCase):
    def test_new_and_unknown_cursors_receive_the_full_snapshot(self):
        snapshot = briefing()
        for cursor in ("", "unknown"):
            with self.subTest(cursor=cursor):
                cache = BriefingDeltaCache()
                response = cache.update(snapshot, AUDIENCE, cursor)
                self.assertEqual(set(response), {"reset", "cursor", "snapshot"})
                self.assertTrue(response["reset"])
                self.assertEqual(response["snapshot"], snapshot)
                self.assertTrue(response["cursor"])
                self.assertNotEqual(response["cursor"], cursor)
                self.assertNotIn(snapshot["revision"], response["cursor"])

    def test_cursor_cannot_be_used_across_audiences(self):
        cache = BriefingDeltaCache()
        old = briefing({"id": "old-id", "title": "Restricted"})
        old_cursor = cache.update(old, AUDIENCE)["cursor"]
        current = briefing(revision="rev-2")
        audiences = (
            ("project-2", "agent-1", frozenset({"legal"}), True),
            ("project-1", "agent-2", frozenset({"legal"}), True),
            ("project-1", "agent-1", frozenset(), True),
            ("project-1", "agent-1", frozenset({"legal"}), False),
        )
        for audience in audiences:
            with self.subTest(audience=audience):
                response = cache.update(current, audience, old_cursor)
                self.assertTrue(response["reset"])
                self.assertEqual(response["snapshot"], current)
                self.assertNotIn("old-id", str(response))
        self.assertFalse(cache.update(old, AUDIENCE, old_cursor)["reset"])

    def test_delta_reports_changed_and_new_items_and_items_leaving_the_projection(self):
        cache = BriefingDeltaCache()
        first = briefing(
            {"id": "old-id", "title": "Evicted"},
            {"id": "changed", "title": "Old title"},
            {"id": "same", "title": "Same title"},
        )
        current = briefing(
            {"id": "same", "title": "Same title"},
            {"id": "changed", "title": "New title"},
            {"id": "new", "title": "New task"},
            revision="rev-2",
            omitted=1,
        )
        current["context_revision"] = "context-2"
        current["project"]["name"] = "Updated project"
        current["reading_order"].reverse()
        initial = cache.update(first, AUDIENCE)
        response = cache.update(current, AUDIENCE, initial["cursor"])
        self.assertNotEqual(response["cursor"], initial["cursor"])
        self.assertEqual(
            response,
            {
                "reset": False,
                "cursor": response["cursor"],
                "revision": "rev-2",
                "context_revision": "context-2",
                "project": {"id": "project-1", "name": "Updated project"},
                "reading_order": ["open_tasks", "decisions"],
                "sections": {
                    "open_tasks": {
                        "upserted": [
                            {"id": "changed", "title": "New title"},
                            {"id": "new", "title": "New task"},
                        ],
                        "removed": ["old-id"],
                        "order": ["same", "changed", "new"],
                        "omitted": 1,
                    },
                },
            },
        )

    def test_order_and_omissions_can_change_without_upserts(self):
        cache = BriefingDeltaCache()
        old = briefing({"id": "a"}, {"id": "b"})
        initial = cache.update(old, AUDIENCE)
        new_order = briefing({"id": "b"}, {"id": "a"}, revision="rev-2")
        reordered = cache.update(new_order, AUDIENCE, initial["cursor"])
        self.assertEqual(
            reordered["sections"],
            {"open_tasks": {"upserted": [], "removed": [], "order": ["b", "a"], "omitted": 0}},
        )
        self.assertIsNone(reordered["project"])
        new_omissions = briefing({"id": "b"}, {"id": "a"}, revision="rev-3", omitted=1)
        shortened = cache.update(new_omissions, AUDIENCE, reordered["cursor"])
        self.assertEqual(
            shortened["sections"],
            {"open_tasks": {"upserted": [], "removed": [], "order": ["b", "a"], "omitted": 1}},
        )

    def test_revision_changes_even_when_the_bounded_projection_stays_equal(self):
        cache = BriefingDeltaCache()
        original = cache.update(briefing(), AUDIENCE)
        response = cache.update(briefing(revision="rev-2"), AUDIENCE, original["cursor"])
        self.assertFalse(response["reset"])
        self.assertEqual(response["sections"], {})
        self.assertIsNone(response["project"])
        self.assertEqual(response["revision"], "rev-2")
        self.assertEqual(response["context_revision"], "rev-2")
        self.assertFalse(
            cache.update(briefing(revision="rev-2"), AUDIENCE, response["cursor"])["reset"]
        )

    def test_current_cursor_and_prior_cursor_remain_retryable(self):
        cache = BriefingDeltaCache()
        previous = cache.update(briefing(), AUDIENCE)
        snapshot = briefing({"id": "new"}, revision="rev-2")
        first = cache.update(snapshot, AUDIENCE, previous["cursor"])
        retry = cache.update(snapshot, AUDIENCE, previous["cursor"])
        self.assertFalse(retry["reset"])
        self.assertEqual(retry["sections"], first["sections"])
        current = cache.update(snapshot, AUDIENCE, first["cursor"])
        self.assertFalse(current["reset"])
        self.assertEqual(current["sections"], {})

    def test_cache_baselines_are_isolated_from_mutated_inputs_and_outputs(self):
        cache = BriefingDeltaCache()
        first = briefing({"id": "task", "title": "Original title"})
        unchanged = deepcopy(first)
        initial = cache.update(first, AUDIENCE)
        self.assertEqual(first, unchanged)
        first["sections"]["open_tasks"]["items"][0]["title"] = "Mutated input"
        initial["snapshot"]["project"]["name"] = "Mutated result"
        response = cache.update(unchanged, AUDIENCE, initial["cursor"])
        self.assertIsNone(response["project"])
        self.assertEqual(response["sections"], {})

    def test_cursor_expires_on_its_deadline(self):
        now = 0.0

        def clock():
            return now

        cache = BriefingDeltaCache(ttl_seconds=10, clock=clock)
        snapshot = briefing()
        initial = cache.update(snapshot, AUDIENCE)
        now = 9.0
        self.assertFalse(cache.update(snapshot, AUDIENCE, initial["cursor"])["reset"])
        now = 10.0
        self.assertTrue(cache.update(snapshot, AUDIENCE, initial["cursor"])["reset"])

    def test_entry_limit_eviction_keeps_recent_cursors(self):
        cache = BriefingDeltaCache(max_entries=2)
        first = cache.update(briefing(), AUDIENCE)
        cache.update(briefing(revision="rev-2"), AUDIENCE)
        newest = briefing(revision="rev-3")
        third = cache.update(newest, AUDIENCE)
        self.assertFalse(cache.update(newest, AUDIENCE, third["cursor"])["reset"])
        self.assertTrue(cache.update(newest, AUDIENCE, first["cursor"])["reset"])

    def test_byte_budget_evicts_old_cursors_even_with_entry_space(self):
        cache = BriefingDeltaCache(max_bytes=3_000)
        first = cache.update(briefing({"id": "a", "title": "a" * 2_000}), AUDIENCE)
        newest = briefing({"id": "b", "title": "b" * 2_000}, revision="rev-2")
        second = cache.update(newest, AUDIENCE)
        self.assertFalse(cache.update(newest, AUDIENCE, second["cursor"])["reset"])
        self.assertTrue(cache.update(newest, AUDIENCE, first["cursor"])["reset"])

    def test_concurrent_retries_can_read_the_same_baseline(self):
        cache = BriefingDeltaCache()
        baseline = cache.update(briefing(), AUDIENCE)
        current = briefing({"id": "a"}, revision="rev-2")
        with ThreadPoolExecutor(max_workers=8) as executor:
            responses = list(
                executor.map(
                    lambda _: cache.update(current, AUDIENCE, baseline["cursor"]), range(32)
                )
            )
        for response in responses:
            self.assertFalse(response["reset"])
            self.assertEqual(response["sections"]["open_tasks"]["upserted"], [{"id": "a"}])

    def test_schema_version_change_resets_the_cursor(self):
        cache = BriefingDeltaCache()
        baseline = cache.update(briefing(), AUDIENCE)
        current = briefing(revision="rev-2")
        current["schema_version"] = 2
        response = cache.update(current, AUDIENCE, baseline["cursor"])
        self.assertTrue(response["reset"])
        self.assertEqual(response["snapshot"], current)
