"""Scoped project health findings and short-lived read diagnostics."""

from __future__ import annotations

from collections import Counter, deque
from datetime import date
from threading import Lock
from time import monotonic

_FAILURE_LABELS = {
    "handoff_unavailable": "Recent checkpoint reads could not be completed.",
    "briefing_unavailable": "Recent reads could not build a project briefing.",
}
_MAX_FINDINGS = 50


class ProjectReadFailures:
    """Bounded process-local counters without query text or record IDs."""

    def __init__(self, *, clock=monotonic, ttl_seconds: int = 900):
        self._clock = clock
        self._ttl_seconds = ttl_seconds
        self._events: deque[tuple[float, tuple, str]] = deque(maxlen=256)
        self._lock = Lock()

    def record(self, audience: tuple, code: str) -> None:
        with self._lock:
            self._events.append((self._clock(), audience, code))

    def counts(self, audience: tuple) -> dict[str, int]:
        with self._lock:
            cutoff = self._clock() - self._ttl_seconds
            while self._events and self._events[0][0] <= cutoff:
                self._events.popleft()
            return dict(Counter(code for _, owner, code in self._events if owner == audience))


def project_health_summary(
    *,
    project_id: str,
    has_purpose: bool,
    documents: list[dict],
    conflicts: list[list[str]],
    checkpoints: list[dict],
    failures: dict[str, int],
    today: date,
) -> dict:
    findings: list[dict] = []
    finding_count = 0

    def add(code: str, message: str, *, row: dict | None = None, count: int | None = None):
        nonlocal finding_count
        finding_count += 1
        if len(findings) >= _MAX_FINDINGS:
            return
        finding: dict = {"code": code, "message": message}
        if row:
            identifier = row.get("id", "")
            if len(identifier) <= 128:
                finding["record_id"] = identifier
            finding["title"] = row["title"][:160]
        if count is not None:
            finding["count"] = count
        findings.append(finding)

    if not has_purpose:
        add("missing_purpose", "Add the project purpose to guide incoming assistants.")
    if not any(
        doc.get("review", {}).get("state") == "approved"
        and doc["review"].get("definition", {}).get("kind") == "sop"
        for doc in documents
    ):
        add("missing_sop", "No approved operating procedure is available.")
    if conflicts:
        add(
            "memory_conflict",
            "Review the possible contradictions in project memories.",
            count=len(conflicts),
        )
    for document in documents:
        review = document.get("review", {})
        state = review.get("state")
        definition = review.get("definition", {})
        if state == "approved" and definition:
            if definition["review_by"] < today.isoformat():
                add("overdue_review", "The scheduled review date has passed.", row=document)
        if state == "proposed":
            add("pending_proposal", "Waiting for a dashboard review.", row=document)
        if state == "conflicted":
            add("divergent_review", "Review the competing approval histories.", row=document)
    for checkpoint in checkpoints:
        if checkpoint["stale"]:
            add(
                "stale_handoff",
                "Project material or evidence changed since this checkpoint.",
                row=checkpoint,
            )
        if checkpoint["remaining"] or checkpoint["blockers"]:
            add("open_handoff", "This checkpoint lists remaining work or blockers.", row=checkpoint)
    for code, count in failures.items():
        if code in _FAILURE_LABELS and count:
            add(code, _FAILURE_LABELS[code], count=count)
    return {
        "project_id": project_id,
        "as_of": today.isoformat(),
        "status": "needs_review" if finding_count else "clear",
        "findings": findings,
        "omitted": finding_count - len(findings),
    }
