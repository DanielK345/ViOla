"""Project the engine's ``CallSnapshot`` onto the published ``BookingSnapshotV2``.

The engine keeps ViOla's call model; the widget, the console and the persisted state
speak snapshot v2. This is the one place that translates, so the two can evolve
separately. Pure function: no I/O and no clock.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime

from src.core.domain.failure import HandoffState, VoiceFailure
from src.core.domain.quote import BookingResult
from src.core.domain.schedule import RideSchedule as PublishedSchedule
from src.core.domain.snapshot import (
    AddressSlot,
    BookingSnapshotV2,
    PlaceView,
    QuoteView,
    SnapshotStatus,
)
from src.core.domain.snapshot_builder import vehicle_slot
from src.core.domain.types import BookingField, VehicleType
from src.core.domain.vehicle import VEHICLE_TYPE_ORDER
from src.core.engine.conversation.schedule import VN_TZ
from src.core.engine.domain import (
    AddressCandidate,
    Booking,
    CallSnapshot,
    CallStatus,
    EndRequest,
    FareQuote,
    RideSchedule,
    ScheduleKind,
)
from src.core.engine.domain import AddressSlot as EngineSlot

_STATUS: dict[CallStatus, SnapshotStatus] = {
    CallStatus.IDLE: "IDLE",
    CallStatus.CONNECTING: "IDLE",
    CallStatus.GREETING: "IDLE",
    CallStatus.COLLECTING_INTENT: "COLLECTING",
    CallStatus.COLLECTING_PICKUP: "COLLECTING",
    CallStatus.CONFIRMING_PICKUP: "COLLECTING",
    CallStatus.COLLECTING_DESTINATION: "COLLECTING",
    CallStatus.CONFIRMING_DESTINATION: "COLLECTING",
    CallStatus.COLLECTING_SCHEDULE: "COLLECTING",
    CallStatus.READY_TO_BOOK: "AWAITING_CONFIRMATION",
    CallStatus.EXECUTING_TOOL: "COLLECTING",
    CallStatus.COMPLETED: "BOOKED",
    CallStatus.HANDOFF_PENDING: "HANDOFF",
    CallStatus.HUMAN_ACTIVE: "HANDOFF",
    CallStatus.FAILED: "ENDED",
}


def place_view_from_candidate(candidate: AddressCandidate) -> PlaceView:
    parts = [candidate.display_address, candidate.ward, candidate.district, candidate.city]
    return PlaceView(
        place_id=candidate.id,
        display_name=candidate.display_address,
        address=", ".join(part for part in parts if part),
        provider="engine",
        city=candidate.city,
        lat=candidate.lat,
        lng=candidate.lng,
    )


def _address_slot(slot: EngineSlot) -> AddressSlot:
    return AddressSlot(
        raw=slot.raw,
        candidates=[place_view_from_candidate(c) for c in slot.candidates],
        selected=place_view_from_candidate(slot.selected) if slot.selected else None,
        confirmed=slot.confirmed,
    )


def _schedule(schedule: RideSchedule | None) -> PublishedSchedule | None:
    if schedule is None:
        return None
    if schedule.kind is ScheduleKind.NOW or schedule.at_epoch_ms is None:
        return PublishedSchedule(kind="now", raw=schedule.display)
    pickup_at = datetime.fromtimestamp(schedule.at_epoch_ms / 1000, VN_TZ).isoformat()
    return PublishedSchedule(kind="scheduled", pickup_at=pickup_at, raw=schedule.display)


def quote_fingerprint(call: CallSnapshot, fare: FareQuote) -> str:
    """Bind a confirmation to the exact addresses, vehicle and amount the customer was shown."""

    schedule = call.schedule
    when = "" if schedule is None else f"{schedule.kind.value}@{schedule.at_epoch_ms or 0}"
    raw = ":".join(
        (
            call.call_id,
            call.pickup.selected.id if call.pickup.selected else "",
            call.destination.selected.id if call.destination.selected else "",
            fare.vehicle_id,
            str(fare.amount),
            f"{fare.distance_km:.1f}",
            when,
        )
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def is_current_fingerprint(call: CallSnapshot, fingerprint: str) -> bool:
    """Whether ``fingerprint`` still names the quote on screen.

    A confirmation carries the fingerprint of the quote the customer saw. If the route,
    the amount, the vehicle or the pickup time has changed since, the old fingerprint no
    longer matches and the confirmation must be refused.
    """

    if call.fare is None:
        return False
    return hmac.compare_digest(quote_fingerprint(call, call.fare), fingerprint)


def _quote(call: CallSnapshot) -> QuoteView | None:
    fare = call.fare
    if fare is None:
        return None
    return QuoteView(
        quote_id=f"{call.call_id}:{fare.vehicle_id}",
        amount=fare.amount,
        currency=fare.currency,
        distance_km=fare.distance_km,
        eta_minutes=fare.eta_minutes,
        fingerprint=quote_fingerprint(call, fare),
        estimated=True,
    )


def _status(call: CallSnapshot, booked: bool) -> SnapshotStatus:
    if call.end_request is EndRequest.CONFIRMED:
        return "ENDED"
    status = _STATUS[call.status]
    if status == "BOOKED" and not booked and call.trip_reference is None:
        return "ENDED"
    if status == "COLLECTING" and call.fare is not None:
        return "QUOTED"
    return status


def _next_required(call: CallSnapshot) -> BookingField | None:
    if call.pickup.selected is None:
        return "pickup"
    if call.destination.selected is None:
        return "destination"
    if call.vehicle_id is None:
        return "vehicle_type"
    return None


def _handoff(call: CallSnapshot, handoff_id: str | None) -> HandoffState | None:
    if call.status not in (CallStatus.HANDOFF_PENDING, CallStatus.HUMAN_ACTIVE):
        return None
    return HandoffState(
        handoff_id=handoff_id or f"handoff:{call.call_id}",
        status="connected" if call.status is CallStatus.HUMAN_ACTIVE else "pending",
        reason_code=call.handoff_reason.value if call.handoff_reason else "UNKNOWN",
    )


def _published_handoff(call: CallSnapshot, handoff_id: str | None, persisted: HandoffState | None) -> HandoffState | None:
    """The persisted record wins while a human is involved; a stale one never reopens a finished call."""
    derived = _handoff(call, handoff_id)
    if persisted is not None and (derived is not None or persisted.status in ("accepted", "connected")):
        return persisted
    return derived


def snapshot_from_call(
    call: CallSnapshot,
    *,
    session_id: str,
    booking: Booking | None = None,
    handoff_id: str | None = None,
    handoff: HandoffState | None = None,
    failure: VoiceFailure | None = None,
    recovered: bool = False,
) -> BookingSnapshotV2:
    selected_vehicle: VehicleType | None = (
        call.vehicle_id if call.vehicle_id in VEHICLE_TYPE_ORDER else None  # type: ignore[assignment]
    )
    published_booking = None
    if booking is not None:
        published_booking = BookingResult(
            booking_id=booking.id,
            status=booking.status.value,
            estimated_fare=booking.fare.amount,
            currency=booking.fare.currency,
            eta_minutes=booking.fare.eta_minutes,
        )
    return BookingSnapshotV2(
        session_id=session_id,
        revision=call.version,
        status=_status(call, booked=booking is not None),
        intent=call.intent.value,
        pickup=_address_slot(call.pickup),
        dropoff=_address_slot(call.destination),
        schedule=_schedule(call.schedule),
        vehicle=vehicle_slot(selected_vehicle),
        quote=_quote(call),
        booking=published_booking,
        # A persisted record (operator accepted or connected) is newer than the engine's own HANDOFF_PENDING.
        handoff=_published_handoff(call, handoff_id, handoff),
        handoff_offer=call.handoff_offer.value if call.handoff_offer else None,
        failure=failure,
        next_required_field=_next_required(call),
        recovered=recovered,
    )
