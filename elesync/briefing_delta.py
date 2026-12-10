"""Short-lived cursors for already authorized, bounded project briefings."""

from __future__ import annotations

import json
from collections import OrderedDict
from collections.abc import Callable
from secrets import token_urlsafe
from sys import getsizeof
from threading import Lock
from time import monotonic
from typing import NamedTuple


class _CachedBriefing(NamedTuple):
    expires_at: float
    audience: tuple
    snapshot: bytes
    size: int


def _audience_size(value: object) -> int:
    # The audience consists of immutable identifiers and authorization flags.
    # Count nested grant elements too, even when they share existing objects.
    size = getsizeof(value)
    if isinstance(value, (tuple, frozenset)):
        size += sum(_audience_size(item) for item in value)
    return size


class BriefingDeltaCache:
    """Keep enough history to retry a cursor until it expires or is evicted.

    Callers must authorize each request and pass its current audience as a tuple
    of immutable values, including the project, principal, and permissions
    affecting the bounded snapshot. Cursors are only valid for the lifetime of
    this cache instance. The byte limit covers stored snapshots and audiences.
    The entry limit bounds the overhead of the cursor index.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = 900,
        max_entries: int = 256,
        max_bytes: int = 8 * 1024 * 1024,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._clock = clock
        self._entries: OrderedDict[str, _CachedBriefing] = OrderedDict()
        self._bytes = 0
        self._lock = Lock()

    def _evict_oldest(self) -> None:
        _, entry = self._entries.popitem(last=False)
        self._bytes -= entry.size

    def update(self, snapshot: dict, audience: tuple, cursor: str = "") -> dict:
        """Compare a current snapshot with the authorized baseline for ``cursor``.

        A removed ID has left the authorized briefing projection. This can
        happen through visibility, status, or window changes as well as deletion.
        An unchanged projection can still have a new revision.
        """
        payload = json.dumps(snapshot, separators=(",", ":")).encode()
        size = getsizeof(payload) + _audience_size(audience)
        baseline = None
        with self._lock:
            now = self._clock()
            while self._entries and next(iter(self._entries.values())).expires_at <= now:
                self._evict_oldest()

            cached = self._entries.get(cursor)
            if cached is not None and cached.audience == audience:
                baseline = cached.snapshot
            if baseline == payload:
                next_cursor = cursor
            else:
                next_cursor = token_urlsafe(24)
                while next_cursor in self._entries:
                    next_cursor = token_urlsafe(24)
                if size <= self._max_bytes and self._max_entries > 0:
                    while self._entries and (
                        len(self._entries) >= self._max_entries
                        or self._bytes + size > self._max_bytes
                    ):
                        self._evict_oldest()
                    self._entries[next_cursor] = _CachedBriefing(
                        now + self._ttl_seconds, audience, payload, size
                    )
                    self._bytes += size

        previous = None
        if baseline is not None:
            previous = snapshot if baseline == payload else json.loads(baseline)
        if (
            previous is None
            or previous["schema_version"] != snapshot["schema_version"]
            or previous["sections"].keys() != snapshot["sections"].keys()
        ):
            return {"reset": True, "cursor": next_cursor, "snapshot": snapshot}

        sections = {}
        for name, section in snapshot["sections"].items():
            old_section = previous["sections"][name]
            if section == old_section:
                continue
            old_items = {item["id"]: item for item in old_section["items"]}
            new_items = {item["id"]: item for item in section["items"]}
            sections[name] = {
                "upserted": [item for key, item in new_items.items() if old_items.get(key) != item],
                "removed": [key for key in old_items if key not in new_items],
                "order": list(new_items),
                "omitted": section["omitted"],
            }
        return {
            "reset": False,
            "cursor": next_cursor,
            "revision": snapshot["revision"],
            "context_revision": snapshot["context_revision"],
            "project": snapshot["project"] if snapshot["project"] != previous["project"] else None,
            "reading_order": snapshot["reading_order"],
            "sections": sections,
        }
