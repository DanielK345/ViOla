"""Project the booking draft onto the v2 snapshot.

Pure function: it reads the draft and the call-level state passed in, and returns a
new snapshot. It is the single place that maps the draft's ``destination`` onto the
snapshot's ``dropoff`` and derives ``status``.
"""

from __future__ import annotations

from src.core.domain.draft import BookingDraft
from src.core.domain.failure import HandoffState, VoiceFailure
from src.core.domain.places import PlaceCandidate
from src.core.domain.schedule import RideSchedule
from src.core.domain.snapshot import (
    AddressSlot,
    BookingSnapshotV2,
    PlaceView,
    QuoteView,
    SnapshotIntent,
    SnapshotStatus,
    VehicleOption,
    VehicleSlot,
)
from src.core.domain.support import PostBookingSupportState
from src.core.domain.types import VehicleType
from src.core.domain.vehicle import _VEHICLE_OPTION_DETAILS, _VEHICLE_SPOKEN_LABELS, VEHICLE_TYPE_ORDER

_ACTIVE_HANDOFF = {"pending", "accepted", "connected"}


def place_view(candidate: PlaceCandidate) -> PlaceView:
    return PlaceView(
        place_id=candidate.place_id,
        display_name=candidate.display_name,
        address=candidate.address,
        provider=candidate.provider,
        city=candidate.city,
    )


def vehicle_slot(selected: VehicleType | None, query: str | None = None) -> VehicleSlot:
    """The fixed ViOla catalog, with the customer's current choice."""

    return VehicleSlot(
        query=query,
        options=[
            VehicleOption(
                value=vehicle_type,
                display_name=_VEHICLE_SPOKEN_LABELS[vehicle_type].capitalize(),
                subtitle=_VEHICLE_OPTION_DETAILS[vehicle_type],
            )
            for vehicle_type in VEHICLE_TYPE_ORDER
        ],
        selected=selected,
    )


def _derive_status(
    draft: BookingDraft,
    handoff: HandoffState | None,
    ended: bool,
) -> SnapshotStatus:
    if ended:
        return "ENDED"
    if handoff is not None and handoff.status in _ACTIVE_HANDOFF:
        return "HANDOFF"
    if draft.booking is not None:
        return "BOOKED"
    if draft.confirmation_status in {"awaiting", "confirmed"}:
        return "AWAITING_CONFIRMATION"
    if draft.quote is not None:
        return "QUOTED"
    started = draft.pickup_query or draft.destination_query or draft.pickup or draft.destination or draft.vehicle_type
    return "COLLECTING" if started else "IDLE"


def snapshot_from_draft(
    draft: BookingDraft,
    *,
    session_id: str,
    intent: SnapshotIntent = "UNKNOWN",
    schedule: RideSchedule | None = None,
    handoff: HandoffState | None = None,
    support: PostBookingSupportState | None = None,
    failure: VoiceFailure | None = None,
    recovered: bool = False,
    ended: bool = False,
) -> BookingSnapshotV2:
    quote = draft.quote
    return BookingSnapshotV2(
        session_id=session_id,
        revision=draft.revision,
        status=_derive_status(draft, handoff, ended),
        intent=intent,
        pickup=AddressSlot(
            raw=draft.pickup_query,
            candidates=[place_view(c) for c in draft.pickup_candidates],
            selected=place_view(draft.pickup) if draft.pickup else None,
            confirmed=draft.pickup is not None,
        ),
        dropoff=AddressSlot(
            raw=draft.destination_query,
            candidates=[place_view(c) for c in draft.destination_candidates],
            selected=place_view(draft.destination) if draft.destination else None,
            confirmed=draft.destination is not None,
        ),
        schedule=schedule,
        vehicle=vehicle_slot(draft.vehicle_type, draft.vehicle_query),
        quote=(
            QuoteView(
                quote_id=quote.quote_id,
                amount=quote.fare_amount,
                currency=quote.currency,
                distance_km=quote.distance_km,
                eta_minutes=quote.eta_minutes,
                fingerprint=quote.fingerprint,
                expires_at=quote.expires_at,
                estimated=quote.estimated,
            )
            if quote
            else None
        ),
        booking=draft.booking,
        handoff=handoff,
        support=support,
        failure=failure,
        next_required_field=draft.next_required_field(),
        cancellation_confirmation_pending=draft.cancellation_confirmation_booking_id is not None,
        recovered=recovered,
    )
