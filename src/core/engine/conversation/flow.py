"""What the agent says and does next, and the operator summary."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import StrEnum

from src.core.engine.domain import (
    AddressCandidate,
    CallSnapshot,
    CallStatus,
    Intent,
    ScheduleKind,
    SlotKind,
    normalize_query,
)


class ActionKind(StrEnum):
    ASK_INTENT = "ASK_INTENT"
    ASK_PICKUP = "ASK_PICKUP"
    ASK_DESTINATION = "ASK_DESTINATION"
    DISAMBIGUATE = "DISAMBIGUATE"
    CONFIRM = "CONFIRM"
    ASK_VEHICLE = "ASK_VEHICLE"
    ASK_SCHEDULE = "ASK_SCHEDULE"
    READY = "READY"


@dataclass(frozen=True, slots=True)
class NextAction:
    kind: ActionKind
    slot: SlotKind | None = None


_ASK_FOR_SLOT = {
    SlotKind.PICKUP: ActionKind.ASK_PICKUP,
    SlotKind.DESTINATION: ActionKind.ASK_DESTINATION,
}


def resting_status(action: NextAction) -> CallStatus:
    """The status a call is in while ``action`` is what it is waiting on.

    Only used when a call comes back from a handoff: ``_prompt_next`` sets the
    status itself for most questions but leaves it alone for the vehicle and
    the schedule, and a call that has just left ``HANDOFF_PENDING`` has nothing
    to leave alone.
    """
    kind, slot = action.kind, action.slot
    if kind is ActionKind.ASK_INTENT:
        return CallStatus.COLLECTING_INTENT
    if kind in (ActionKind.ASK_PICKUP, ActionKind.DISAMBIGUATE) and slot is SlotKind.PICKUP:
        return CallStatus.COLLECTING_PICKUP
    if kind in (ActionKind.ASK_DESTINATION, ActionKind.DISAMBIGUATE):
        return CallStatus.COLLECTING_DESTINATION
    if kind is ActionKind.CONFIRM:
        return CallStatus.CONFIRMING_PICKUP if slot is SlotKind.PICKUP else CallStatus.CONFIRMING_DESTINATION
    if kind is ActionKind.ASK_SCHEDULE:
        return CallStatus.COLLECTING_SCHEDULE
    if kind is ActionKind.READY:
        return CallStatus.READY_TO_BOOK
    return CallStatus.CONFIRMING_DESTINATION


def next_action(snapshot: CallSnapshot) -> NextAction:
    """What the agent should do next, given only the persisted state."""
    if snapshot.intent is Intent.UNKNOWN:
        return NextAction(ActionKind.ASK_INTENT)

    for slot in (SlotKind.PICKUP, SlotKind.DESTINATION):
        value = getattr(snapshot, slot.value)
        if not value.raw:
            return NextAction(_ASK_FOR_SLOT[slot], slot)
        if value.selected is None:
            if len(value.candidates) > 1:
                return NextAction(ActionKind.DISAMBIGUATE, slot)
            return NextAction(_ASK_FOR_SLOT[slot], slot)
        if not value.confirmed:
            return NextAction(ActionKind.CONFIRM, slot)

    if not snapshot.vehicle_id:
        return NextAction(ActionKind.ASK_VEHICLE)
    # Only a ride needs a pickup time. Someone who asked what a route costs is
    # owed the price, not a question about when they are leaving.
    if snapshot.schedule is None and snapshot.intent is Intent.BOOK_RIDE:
        return NextAction(ActionKind.ASK_SCHEDULE)
    return NextAction(ActionKind.READY)


#: Two geocoder results this close are the same doorstep. A taxi cannot pick up
#: and drop off at the same spot, and "Hồ Gươm" resolves to slightly different
#: points depending on which provider answered, so equality of ids is not enough.
_SAME_PLACE_METERS = 40.0


def _distance_meters(a: AddressCandidate, b: AddressCandidate) -> float:
    radius = 6_371_000.0
    d_lat = math.radians(b.lat - a.lat)
    d_lng = math.radians(b.lng - a.lng)
    h = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(a.lat)) * math.cos(math.radians(b.lat)) * math.sin(d_lng / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(h))


def is_same_place(a: AddressCandidate | None, b: AddressCandidate | None) -> bool:
    """Whether pickup ``a`` and destination ``b`` name one place.

    Same id, same normalized address, or coordinates within a few steps of each
    other. The last matters because the providers disagree about where a
    landmark is by tens of metres.
    """
    if a is None or b is None:
        return False
    if a.id == b.id or normalize_query(a.display_address) == normalize_query(b.display_address):
        return True
    return _distance_meters(a, b) <= _SAME_PLACE_METERS


#: Administrative prefixes, so "Hoàn Kiếm" and "Quận Hoàn Kiếm" compare equal
#: when deciding whether the read-back already said it.
_AREA_PREFIX = re.compile(r"^(?:quan|huyen|thi xa|thanh pho|tinh|phuong|xa)\s+")


def _already_said(spoken: str, part: str) -> bool:
    """Whether ``part`` is already the tail of what has been said.

    Anchored at the end rather than searched anywhere, because a place can carry
    a city inside its own name: "Ga Hà Nội, 120 Lê Duẩn" has not said which city
    it is in, and dropping "Hà Nội" from that read-back would lose real
    information.
    """
    target = _AREA_PREFIX.sub("", normalize_query(part))
    if not target:
        return True
    tail = [_AREA_PREFIX.sub("", normalize_query(segment)) for segment in spoken.split(",")]
    return target in tail[-2:]


def read_back(slot: SlotKind, candidate: AddressCandidate) -> str:
    """Spoken read-back used to obtain explicit confirmation.

    The district and the city are appended only when the address has not
    already ended with them. A geocoder that returns a whole formatted address
    — Goong puts ``formatted_address`` straight into ``display_address`` and
    then reports the city separately — would otherwise have the agent say
    "…, Hoàn Kiếm, Hà Nội, Hà Nội", and a read-back that stutters is one the
    customer has to parse twice before they can agree to it.
    """
    label = "Điểm đón" if slot is SlotKind.PICKUP else "Điểm đến"
    spoken = candidate.display_address
    for part in (candidate.district, candidate.city):
        if part and not _already_said(spoken, part):
            spoken = f"{spoken}, {part}"
    return f"{label} là {spoken}. Thông tin này đã đúng chưa ạ?"


_INTENT_TEXT: dict[Intent, str] = {
    Intent.BOOK_RIDE: "Khách muốn đặt xe",
    Intent.FARE_ESTIMATE: "Khách hỏi giá cước",
    Intent.TRIP_STATUS: "Khách tra cứu chuyến đi",
    Intent.UNKNOWN: "Chưa xác định được yêu cầu của khách",
}


def summarize_for_operator(snapshot: CallSnapshot) -> str:
    """Short Vietnamese context summary attached to every handoff."""
    lines = [_INTENT_TEXT[snapshot.intent] + "."]

    for slot, label in ((SlotKind.PICKUP, "Điểm đón"), (SlotKind.DESTINATION, "Điểm đến")):
        value = getattr(snapshot, slot.value)
        if value.confirmed and value.selected:
            lines.append(f"{label}: {value.selected.display_address} (đã xác nhận).")
        elif value.selected:
            lines.append(f"{label}: {value.selected.display_address} (chưa xác nhận).")
        elif len(value.candidates) > 1:
            options = " / ".join(c.display_address for c in value.candidates)
            lines.append(f'{label}: khách nói "{value.raw}" — còn mơ hồ giữa {options}.')
        elif value.raw:
            lines.append(f'{label}: khách nói "{value.raw}" — chưa tìm được địa chỉ khớp.')
        else:
            lines.append(f"{label}: chưa có thông tin.")

    # A scheduled pickup is the first thing the operator needs: a ride for
    # 20:00 is a different job from one they are dispatching right now.
    if snapshot.schedule is not None and snapshot.schedule.kind is ScheduleKind.LATER:
        lines.append(f"Khách hẹn đón lúc {snapshot.schedule.display}.")

    if snapshot.recognition_failures > 0:
        lines.append(f"Nghe không rõ {snapshot.recognition_failures} lần.")
    if snapshot.last_error:
        lines.append(f"Lỗi hệ thống: {snapshot.last_error}")
    return " ".join(lines)
