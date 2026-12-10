"""Bounded review schemas for standard procedures and recurring jobs."""

import re
from datetime import date

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]")
_MAX_LIST_ITEMS = 20
_COMMON_TEXT_FIELDS = {"owner": 120, "review_by": 10}
_COMMON_LIST_FIELDS = {"steps": 500, "checks": 500}
_JOB_TEXT_FIELDS = {"cadence": 120, "trigger": 500, "signoff_by": 120}


def _text(field: str, value: object, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string.")
    value = value.strip()
    if not value or len(value) > limit or _CONTROL_CHARACTERS.search(value):
        raise ValueError(f"{field} must contain 1 to {limit} characters of text.")
    return value


def normalize_definition(kind: str, definition: dict) -> dict:
    """Validate the definition for a review and return a normalized copy."""
    if kind not in ("sop", "job") or not isinstance(definition, dict):
        raise ValueError("A governed definition must be an SOP or recurring job object.")
    text_fields = _COMMON_TEXT_FIELDS
    list_fields = _COMMON_LIST_FIELDS
    if kind == "job":
        text_fields = {**text_fields, **_JOB_TEXT_FIELDS}
        list_fields = {**list_fields, "tools": 120}
    expected = text_fields.keys() | list_fields.keys()
    if definition.keys() != expected:
        raise ValueError(
            f"A {kind} definition requires exactly these fields: {', '.join(sorted(expected))}."
        )
    normalized: dict = {
        field: _text(field, definition[field], limit) for field, limit in text_fields.items()
    }
    if kind == "job" and not all(
        char.isalnum() or char in "_-" for char in normalized["signoff_by"]
    ):
        raise ValueError("signoff_by must be the named dashboard admin's username.")
    review_by = normalized["review_by"]
    try:
        if date.fromisoformat(review_by).isoformat() != review_by:
            raise ValueError
    except ValueError:
        raise ValueError("review_by must be an ISO date in YYYY-MM-DD format.") from None
    for field, limit in list_fields.items():
        items = definition[field]
        if not isinstance(items, list) or len(items) > _MAX_LIST_ITEMS:
            raise ValueError(f"{field} must be a list of up to {_MAX_LIST_ITEMS} entries.")
        if not items and field != "tools":
            raise ValueError(f"{field} must include at least one entry.")
        normalized[field] = [_text(field, item, limit) for item in items]
    return normalized
