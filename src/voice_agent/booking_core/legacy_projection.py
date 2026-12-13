"""Project the engine's call state onto the legacy ``BookingDraft``.

The widget still renders the v1 topic and the post-booking tools read the draft, so while
both exist the engine is the source of truth and the draft is a view of it. Delete this
module with the v1 topic in Phase 4.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.core.domain.draft import BookingDraft
from src.core.domain.places import PlaceCandidate
from src.core.domain.quote import BookingResult, QuoteSnapshot
from src.core.domain.vehicle import VEHICLE_TYPE_ORDER
from src.core.engine.domain import AddressCandidate, AddressSlot, CallSnapshot, CallStatus

_QUOTE_VIEW_MINUTES = 15  # display only: an engine estimate carries no expiry of its own


def _place(candidate: AddressCandidate) -> PlaceCandidate:
    provider, _, _ = candidate.id.partition(":")
    return PlaceCandidate(
        place_id=candidate.id,
        display_name=candidate.display_address.split(",")[0].strip() or candidate.display_address,
        address=candidate.display_address,
        provider=provider or "engine",
        city=candidate.city,
    )


def _project_slot(draft: BookingDraft, target: str, slot: AddressSlot) -> None:
    selected = _place(slot.selected) if slot.selected is not None else None
    candidates = [] if selected is not None else [_place(c) for c in slot.candidates]
    setattr(draft, target, selected)
    setattr(draft, f"{target}_query", slot.raw)
    setattr(draft, f"{target}_candidates", candidates)


def project_call_onto_draft(draft: BookingDraft, call: CallSnapshot, booking: BookingResult | None) -> None:
    """Overwrite ``draft`` in place so it reads the same as ``call``."""

    _project_slot(draft, "pickup", call.pickup)
    _project_slot(draft, "destination", call.destination)
    draft.pending_candidate_target = (
        "pickup"
        if draft.pickup is None and draft.pickup_candidates
        else "destination"
        if draft.destination is None and draft.destination_candidates
        else None
    )
    draft.vehicle_type = call.vehicle_id if call.vehicle_id in VEHICLE_TYPE_ORDER else None  # type: ignore[assignment]

    quote = None
    if call.fare is not None and draft.pickup and draft.destination and draft.vehicle_type:
        quote = QuoteSnapshot(
            quote_id=f"{call.call_id}:{call.fare.vehicle_id}",
            pickup_place_id=draft.pickup.place_id,
            destination_place_id=draft.destination.place_id,
            vehicle_type=draft.vehicle_type,
            fare_amount=call.fare.amount,
            currency=call.fare.currency,
            distance_km=call.fare.distance_km,
            eta_minutes=call.fare.eta_minutes,
            expires_at=(datetime.now(UTC) + timedelta(minutes=_QUOTE_VIEW_MINUTES)).isoformat(),
        )
    draft.quote = quote
    if booking is not None:
        draft.confirmation_status = "confirmed"
    elif quote is not None and call.status is CallStatus.READY_TO_BOOK:
        draft.confirmation_status = "awaiting"
    else:
        draft.confirmation_status = "not_requested"
    draft.confirmation_fingerprint = (
        quote.fingerprint if quote and draft.confirmation_status != "not_requested" else None
    )
    draft.booking = booking
    draft.revision = call.version
