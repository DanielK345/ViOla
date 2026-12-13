"""What an operator may see of the conversation: the latest snapshot and a redacted transcript.

Kept apart from ``handoff_privacy`` so that file stays about the legacy booking-state projection.
The same rule applies as there: place names and coordinates from a real geocoder are the customer's
real addresses, so they are shown only for providers on the allowlist and masked otherwise.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from src.core.domain.snapshot import BookingSnapshotV2
from src.core.engine.domain.pii import redact_text

MAX_TRANSCRIPT_ENTRIES = 40
MAX_TRANSCRIPT_TEXT = 300
_ROLES = frozenset({"agent", "customer", "operator", "system"})
MASKED_PLACE = "Địa điểm đã xác nhận"


def _mask_place(place: Mapping[str, Any], safe_providers: frozenset[str]) -> dict[str, Any]:
    if place.get("provider") in safe_providers:
        return dict(place)
    return {
        **place,
        "display_name": MASKED_PLACE,
        "address": "",
        "lat": None,
        "lng": None,
    }


def safe_snapshot(value: object, safe_providers: frozenset[str]) -> dict[str, Any] | None:
    """The v2 snapshot as an operator console may receive it, or None when it is not a valid snapshot."""

    if not isinstance(value, Mapping):
        return None
    try:
        snapshot = BookingSnapshotV2.model_validate(value).model_dump(mode="json")
    except ValidationError:
        return None
    for key in ("pickup", "dropoff"):
        slot = snapshot[key]
        slot["raw"] = redact_text(slot["raw"]) if slot.get("raw") else slot.get("raw")
        if slot.get("selected"):
            slot["selected"] = _mask_place(slot["selected"], safe_providers)
        slot["candidates"] = [_mask_place(place, safe_providers) for place in slot.get("candidates", [])[:5]]
    return snapshot


def safe_transcript(value: object) -> list[dict[str, Any]]:
    """Last turns, redacted again here even though the engine stores them redacted: defence in depth."""

    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        return []
    rows: list[dict[str, Any]] = []
    for item in value[-MAX_TRANSCRIPT_ENTRIES:]:
        if not isinstance(item, Mapping):
            continue
        role = str(item.get("role") or "")
        text = item.get("text")
        if role not in _ROLES or not isinstance(text, str) or not text.strip():
            continue
        at = item.get("at")
        rows.append(
            {
                "role": role,
                "text": redact_text(text.strip())[:MAX_TRANSCRIPT_TEXT],
                "at": at if isinstance(at, int) else 0,
            }
        )
    return rows
