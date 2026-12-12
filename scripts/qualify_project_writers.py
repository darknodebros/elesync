"""Exercise a real older checkout, exclusively in temporary synthetic vaults."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from elesync import crypto
from elesync.service import MemoryService
from elesync.store import MemoryStore

WRITER = """
import sys
from elesync.store import MemoryStore
key = bytes.fromhex(sys.argv[2]) or None
with MemoryStore(sys.argv[1], key=key) as store:
    print("ready", flush=True)
    input()
    try:
        store.create_project("Legacy mutation")
    except (ValueError, RuntimeError) as error:
        print(type(error).__name__)
    else:
        sys.exit("Legacy write succeeded")
"""


def qualify(checkout, encrypted, warm):
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        key = None
        if encrypted:
            key = os.urandom(32)
            crypto.write_meta(vault, crypto.new_salt(), *crypto.default_limits())

        def older():
            process = subprocess.Popen(
                [sys.executable, "-c", WRITER, tmp, (key or b"").hex()],
                cwd=checkout,
                env={**os.environ, "PYTHONPATH": str(checkout)},
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            )
            assert process.stdout.readline().strip() == "ready"
            return process

        with MemoryStore(vault, key=key) as store:
            project = store.create_project("Synthetic pilot")["id"]
            if warm:
                process = older()
            client = MemoryService(store, project_id=project)
            proposal = client.propose_decision(project, "pilot", "Ready", "Checks", "Report")
            store.review_project_decision(project, proposal["id"], "approve", actor="tester")
            definition = {
                "owner": "Operator",
                "steps": ["Inspect candidate"],
                "checks": ["Verify report"],
                "review_by": "2031-02-01",
            }
            for kind in ("sop", "job"):
                if kind == "job":
                    definition.update(
                        cadence="Per build",
                        trigger="Build complete",
                        tools=["Dashboard"],
                        signoff_by="tester",
                    )
                record = client.propose_project_definition(
                    project, kind, kind, kind, "Checks", "Report", definition
                )
                store.review_project_decision(project, record["id"], "approve", actor="tester")
            run = client.propose_job_run(project, record["id"], "rc1", "Passed", "Report")
            store.review_project_decision(project, run["id"], "approve", actor="tester")
            checkpoint = client.create_handoff_checkpoint(
                project, "Resume", ["Tested"], [], [], [proposal["id"]]
            )
            expected = store.project_snapshot()
            manifest = store._projects_path()
            before = manifest.read_bytes()
            if not warm:
                process = older()
            output, _ = process.communicate("\n", timeout=15)
            assert process.returncode == 0 and output.strip() in {
                "VaultRecoveryRequired",
                "ValueError",
            }
            assert before == manifest.read_bytes()
            assert store.project_snapshot() == expected
        if not encrypted:
            (vault / "index.db").unlink()
        with MemoryStore(vault, key=key) as reopened:
            assert reopened.project_snapshot() == expected
            result = MemoryService(reopened).resume_handoff_checkpoint(project, checkpoint["id"])
            assert not result["stale"]
        print("PASS", "encrypted" if encrypted else "plain", "already open" if warm else "cold")


if __name__ == "__main__":
    checkout = Path(sys.argv[1]).resolve()
    if not (checkout / "elesync/store.py").exists():
        sys.exit("Supply the path to an older EleSync checkout.")
    for encrypted in (False, True):
        for warm in (False, True):
            qualify(checkout, encrypted, warm)
