"""Deterministic booking preconditions.

Product invariant (``AGENTS.md``): never book a ride until both pickup and
destination have been normalized *and* explicitly confirmed by the customer.

This is the **authoritative** guard. ``web-v2/src/lib/booking-guard.ts`` is a
UI mirror that keeps the client from offering an unsafe action; it is not an
authorization decision and the server never trusts it.

``docs/claude-mvp-demo-guide.md`` §7 is explicit that no LLM call participates
here — confirmation, coordinate validity and idempotency are deterministic.
"""

from __future__ import annotations

import math

from .models import AddressSlot, SlotKind

_SLOT_LABEL: dict[SlotKind, str] = {
    SlotKind.PICKUP: "điểm đón",
    SlotKind.DESTINATION: "điểm đến",
}


def _finite(value: float) -> bool:
    return math.isfinite(value)


def slot_blockers(slot: AddressSlot, kind: SlotKind) -> list[str]:
    """Vietnamese, customer-facing reasons this slot is not bookable yet."""
    label = _SLOT_LABEL[kind]
    selected = slot.selected
    if selected is None:
        if len(slot.candidates) > 1:
            return [f"Cần chọn đúng {label} trong danh sách gợi ý."]
        return [f"Chưa có {label} đã được chuẩn hoá."]
    if not _finite(selected.lat) or not _finite(selected.lng):
        return [f"Không xác định được toạ độ của {label}."]
    if not slot.confirmed:
        return [f"Khách chưa xác nhận {label}."]
    return []


def booking_blockers(pickup: AddressSlot, destination: AddressSlot) -> list[str]:
    """Every unmet precondition, not just the first."""
    return [
        *slot_blockers(pickup, SlotKind.PICKUP),
        *slot_blockers(destination, SlotKind.DESTINATION),
    ]


def booking_idempotency_key(
    call_id: str,
    pickup: AddressSlot,
    destination: AddressSlot,
    vehicle_id: str | None,
) -> str:
    """Stable for a given call plus confirmed pickup/destination/vehicle.

    A retry after a timeout therefore cannot create a second ride, while a
    corrected address legitimately produces a new booking.
    """
    pickup_id = pickup.selected.id if pickup.selected else "none"
    destination_id = destination.selected.id if destination.selected else "none"
    return f"{call_id}:{pickup_id}:{destination_id}:{vehicle_id or 'none'}"


def reject_slot(slot: AddressSlot) -> AddressSlot:
    """Clearing a confirmation must also clear anything derived from it."""
    return slot.model_copy(update={"selected": None, "confirmed": False})
