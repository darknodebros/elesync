"""Lock the MCP contract that configured AI clients depend on.

Tool names, parameter names, JSON types, defaults and required-ness are what a
client (and the model driving it) learned. Changing any of them silently breaks
users who upgrade. If a change here is intentional, update CONTRACT in the same
commit and call it out in the CHANGELOG — prefer keeping the old name working.
"""

import asyncio
import json
import tempfile
import unittest

from tests.owner_fixture import owner_vault

REQUIRED = object()

# tool -> {param: (json type, default or REQUIRED)}
CONTRACT = {
    "recall": {
        "query": ("string", REQUIRED),
        "limit": ("integer", 8),
        "source": ("string", ""),
        "type": ("string", ""),
        "semantic_weight": ("number", -1.0),
    },
    "list_projects": {},
    "recall_project": {
        "project_id": ("string", REQUIRED),
        "query": ("string", REQUIRED),
        "limit": ("integer", 8),
    },
    "project_context": {
        "project_id": ("string", REQUIRED),
        "query": ("string", ""),
        "document_kind": ("string", ""),
        "offset": ("integer", 0),
        "limit": ("integer", 20),
        "max_chars": ("integer", 100_000),
    },
    "project_bootstrap": {"project_id": ("string", REQUIRED)},
    "context_delta": {"project_id": ("string", REQUIRED), "cursor": ("string", "")},
    "context_health": {"project_id": ("string", REQUIRED)},
    "project_definition": {
        "project_id": ("string", REQUIRED),
        "definition_id": ("string", REQUIRED),
    },
    "project_definition_propose": {
        "project_id": ("string", REQUIRED),
        "kind": ("string", REQUIRED),
        "key": ("string", REQUIRED),
        "title": ("string", REQUIRED),
        "rationale": ("string", REQUIRED),
        "evidence": ("string", REQUIRED),
        "definition": ("object", REQUIRED),
        "replaces": ("string", ""),
    },
    "job_run_propose": {
        "project_id": ("string", REQUIRED),
        "job_id": ("string", REQUIRED),
        "run_id": ("string", REQUIRED),
        "summary": ("string", REQUIRED),
        "evidence": ("string", REQUIRED),
    },
    "handoff_create": {
        "project_id": ("string", REQUIRED),
        "title": ("string", REQUIRED),
        "completed": ("array", REQUIRED),
        "remaining": ("array", REQUIRED),
        "blockers": ("array", REQUIRED),
        "evidence_ids": ("array", REQUIRED),
        "task_id": ("string", ""),
        "request_id": ("string", ""),
        "base_revision": ("string", ""),
    },
    "handoff_resume": {
        "project_id": ("string", REQUIRED),
        "checkpoint_id": ("string", REQUIRED),
    },
    "decision_propose": {
        "project_id": ("string", REQUIRED),
        "key": ("string", REQUIRED),
        "title": ("string", REQUIRED),
        "rationale": ("string", REQUIRED),
        "evidence": ("string", REQUIRED),
        "replaces": ("string", ""),
    },
    "save_project_document": {
        "project_id": ("string", REQUIRED),
        "title": ("string", REQUIRED),
        "body": ("string", REQUIRED),
        "kind": ("string", "knowledge"),
    },
    "remember": {
        "content": ("string", REQUIRED),
        "type": ("string", "note"),
        "tags": ("string", ""),
        "source": ("string", "ai"),
        "scopes": ("string", ""),
        "supersedes": ("string", ""),
        "template": ("string", ""),
        "fields": ("string", ""),
    },
    "forget": {"memory_id": ("string", REQUIRED)},
    "memory_status": {},
    "list_scopes": {},
    "find_conflicts": {},
    "history": {"memory_id": ("string", REQUIRED)},
    "link_memories": {
        "source_id": ("string", REQUIRED),
        "target_id": ("string", REQUIRED),
        "relation": ("string", "related"),
        "remove": ("boolean", False),
    },
    "related_memories": {"memory_id": ("string", REQUIRED)},
    "audit_log": {
        "last": ("integer", 50),
        "operation": ("string", ""),
        "client": ("string", ""),
    },
}

RESOURCES = {"memory://recent", "memory://templates"}


class TestMCPContract(unittest.TestCase):
    def setUp(self) -> None:
        try:
            from mcp.server.fastmcp import FastMCP  # noqa: F401
        except ImportError:
            self.skipTest("MCP SDK not installed")
        from elesync.mcp_server import build_server

        self.tmp = tempfile.TemporaryDirectory()
        owner_vault(self, self.tmp.name)
        self.server = build_server(self.tmp.name)
        self.store = self.server.elesync_store

    def tearDown(self) -> None:
        if hasattr(self, "store"):
            self.store.close()
        if hasattr(self, "tmp"):
            self.tmp.cleanup()

    def test_tool_names_are_locked(self) -> None:
        tools = asyncio.run(self.server.list_tools())
        self.assertEqual(sorted(t.name for t in tools), sorted(CONTRACT))

    def test_tool_effects(self) -> None:
        destructive = {"forget", "remember", "link_memories"}
        writes = destructive | {
            "decision_propose",
            "project_definition_propose",
            "job_run_propose",
            "handoff_create",
            "save_project_document",
        }
        repeatable = {
            "forget",
            "link_memories",
            "job_run_propose",
            "decision_propose",
            "project_definition_propose",
        }
        for tool in asyncio.run(self.server.list_tools()):
            with self.subTest(tool=tool.name):
                hints = tool.annotations
                self.assertIs(hints.readOnlyHint, tool.name not in writes)
                self.assertIs(hints.destructiveHint, tool.name in destructive)
                self.assertIs(
                    hints.idempotentHint, tool.name not in writes or tool.name in repeatable
                )
                self.assertIs(hints.openWorldHint, False)

    def test_tool_parameters_are_locked(self) -> None:
        tools = {t.name: t for t in asyncio.run(self.server.list_tools())}
        for name, params in CONTRACT.items():
            with self.subTest(tool=name):
                schema = tools[name].inputSchema
                props = schema.get("properties", {})
                self.assertEqual(sorted(props), sorted(params), "parameter names changed")
                required = {p for p, (_, default) in params.items() if default is REQUIRED}
                self.assertEqual(set(schema.get("required", [])), required, "required set changed")
                for param, (json_type, default) in params.items():
                    with self.subTest(param=param):
                        self.assertEqual(props[param].get("type"), json_type)
                        if default is not REQUIRED:
                            self.assertEqual(props[param].get("default"), default)

    def test_bootstrap_returns_versioned_json(self) -> None:
        project = self.store.create_project("MCP pilot")
        result = asyncio.run(
            self.server.call_tool("project_bootstrap", {"project_id": project["id"]})
        )
        content = result[0] if isinstance(result, tuple) else result
        snapshot = json.loads(content[0].text)
        self.assertEqual(snapshot["schema_version"], 1)
        self.assertEqual(snapshot["project"]["id"], project["id"])
        self.assertTrue(snapshot["revision"])

    def test_tools_have_descriptions(self) -> None:
        # The description is what the model reads to decide when to call a tool.
        for tool in asyncio.run(self.server.list_tools()):
            with self.subTest(tool=tool.name):
                self.assertGreaterEqual(len((tool.description or "").strip()), 30)

    def test_resources_are_locked(self) -> None:
        resources = asyncio.run(self.server.list_resources())
        self.assertEqual({str(r.uri) for r in resources}, RESOURCES)


if __name__ == "__main__":
    unittest.main()
