"""Shadow-mode comparison between the legacy draft and the engine's snapshot."""

from __future__ import annotations

from dataclasses import dataclass

from src.core.domain.draft import BookingDraft
from src.core.engine.domain import CallSnapshot


@dataclass(frozen=True)
class FieldDiff:
    field: str
    legacy: str | None
    core: str | None


def _norm(value: str | None) -> str | None:
    return " ".join(value.lower().split()) if value else None


def _core_place(slot: object) -> str | None:
    selected = getattr(slot, "selected", None)
    return selected.display_address if selected is not None else None


def diff_draft_vs_call(draft: BookingDraft, call: CallSnapshot) -> list[FieldDiff]:
    """List the fields on which the two brains disagree. Pure; logs nothing itself."""

    out: list[FieldDiff] = []
    pairs = (
        ("pickup", draft.pickup.display_name if draft.pickup else None, _core_place(call.pickup)),
        ("dropoff", draft.destination.display_name if draft.destination else None, _core_place(call.destination)),
        ("vehicle", draft.vehicle_type, call.vehicle_id),
        ("quoted", "yes" if draft.quote is not None else None, "yes" if call.fare is not None else None),
        ("booked", "yes" if draft.booking is not None else None, "yes" if call.trip_reference else None),
    )
    for name, legacy, core in pairs:
        # Display strings differ in casing and spacing between providers; only a different
        # place, or one side empty, is a real disagreement.
        if _norm(legacy) != _norm(core) and not _same_place(legacy, core):
            out.append(FieldDiff(name, legacy, core))
    return out


def _same_place(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    x, y = _norm(a) or "", _norm(b) or ""
    return x in y or y in x


__all__ = ["FieldDiff", "diff_draft_vs_call"]
