"""One typed turn through the conversation engine, over the REST transport.

The voice worker and the text chat now share one brain: both drive
``ConversationMachine``. This service is the REST host of that machine. It restores the
call from the session row, applies the turn, saves the new state and answers in the shape
the widget already reads, so the text path no longer needs a second agent.
"""

from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

from src.backend.maps.providers.factory import get_geocoding_provider, get_routing_provider
from src.backend.services.booking_service import BookingService
from src.backend.services.engine_gateway import DurableEngineGateway, IssuedQuote
from src.backend.services.engine_tools import EngineTools
from src.backend.services.handoff_service import HandoffService
from src.backend.services.maps_service import MapsService
from src.backend.services.quote_service import QuoteService
from src.core.engine.conversation import ConversationConfig, ConversationMachine, summarize_for_operator
from src.core.engine.conversation.recording import RecordingSink
from src.core.engine.domain import AuthUser, Booking, CallSnapshot, CallStatus, EndRequest, UserRole

ENGINE_KEY = "engine"
_FALLBACK_MESSAGE = "Em đang hỗ trợ anh/chị."
_BOOKED_MESSAGE = "Chuyến xe của bạn đã được đặt. Bạn cần hỗ trợ gì thêm không?"
_HANDED_OFF_MESSAGE = "Yêu cầu của bạn đã được chuyển đến tổng đài viên."

#: What the widget calls each step. Only CONFIRM is load-bearing: it opens the confirm dialog.
_STEP_BY_STATUS = {
    CallStatus.COLLECTING_PICKUP: "COLLECT_PICKUP",
    CallStatus.CONFIRMING_PICKUP: "SELECT_PICKUP_CANDIDATE",
    CallStatus.COLLECTING_DESTINATION: "COLLECT_DESTINATION",
    CallStatus.CONFIRMING_DESTINATION: "SELECT_DESTINATION_CANDIDATE",
    CallStatus.COLLECTING_SCHEDULE: "COLLECT_SCHEDULE",
    CallStatus.READY_TO_BOOK: "CONFIRM",
    CallStatus.COMPLETED: "COMPLETED",
}

IssuedQuotes = dict[tuple[str, str, str], IssuedQuote]
ToolsFactory = Callable[[str, str, Callable[[str], Awaitable[str]], IssuedQuotes], EngineTools]


def _default_tools(
    session_id: str, user_id: str, create_handoff: Callable[[str], Awaitable[str]], issued: IssuedQuotes
) -> EngineTools:
    gateway = DurableEngineGateway(
        session_id=session_id,
        user_id=user_id,
        maps=MapsService(),
        quotes=QuoteService(),
        bookings=BookingService(),
        create_handoff=create_handoff,
        issued=issued,
    )
    return EngineTools(
        geocoder=get_geocoding_provider(),
        router=get_routing_provider(),
        create_booking=gateway.create_booking,
        request_handoff=gateway.request_handoff,
        on_quote=gateway.on_quote,
    )


class EngineTextService:
    def __init__(self, *, tools_factory: ToolsFactory | None = None, handoffs: HandoffService | None = None) -> None:
        self._tools_factory = tools_factory or _default_tools
        self._handoffs = handoffs or HandoffService()

    async def handle(
        self,
        session: dict[str, object],
        session_id: str,
        text: str,
        confidence: float | None = None,
    ) -> dict[str, object]:
        """Apply one customer turn to ``session`` (mutated in place) and return the widget response."""

        user_id = str(session.get("user_id") or "")

        async def create_handoff(reason: str) -> str:
            snapshot = sink.snapshot
            record = await self._handoffs.create_handoff_durable(
                {
                    "session_id": session_id,
                    "reason": reason,
                    "reason_code": snapshot.handoff_reason.value
                    if snapshot and snapshot.handoff_reason
                    else "USER_REQUEST",
                    "summary": summarize_for_operator(snapshot) if snapshot else reason,
                    "queue": "GENERAL_OPERATOR",
                }
            )
            session["handoff_id"] = record["handoff_id"]
            return json.dumps({"status": "pending", "handoff_id": record["handoff_id"]})

        sink = RecordingSink()
        restored = _restore(session)
        issued = _restore_quotes(session)
        machine = ConversationMachine(
            call_id=session_id,
            actor=AuthUser(id=user_id, role=UserRole.CUSTOMER, display_name="Khách", phone=None),
            tools=self._tools_factory(session_id, user_id, create_handoff, issued),  # type: ignore[arg-type]
            sink=sink,
            config=ConversationConfig(),
            started_at=int(time.time() * 1000),
            snapshot=restored[0],
        )
        if restored[1] is not None:
            sink.booking = restored[1]
        if restored[0] is None:
            await machine.start()
            sink.spoken.clear()  # the widget shows its own greeting

        sink.snapshot = machine.snapshot
        await machine.submit_utterance(text, confidence)
        call = machine.snapshot

        session["agent_state"] = {
            ENGINE_KEY: {
                "snapshot": call.model_dump(mode="json"),
                "booking": sink.booking.model_dump(mode="json") if sink.booking else None,
                "quotes": [{"key": list(key), **quote.to_json()} for key, quote in issued.items()],
            }
        }
        return _respond(session, call, sink.booking, " ".join(sink.spoken))


def _restore(session: dict[str, object]) -> tuple[CallSnapshot | None, Booking | None]:
    raw = session.get("agent_state")
    engine = raw.get(ENGINE_KEY) if isinstance(raw, dict) else None
    if not isinstance(engine, dict) or not engine.get("snapshot"):
        return None, None
    booking = Booking.model_validate(engine["booking"]) if engine.get("booking") else None
    return CallSnapshot.model_validate(engine["snapshot"]), booking


def _restore_quotes(session: dict[str, object]) -> IssuedQuotes:
    raw = session.get("agent_state")
    engine = raw.get(ENGINE_KEY) if isinstance(raw, dict) else None
    items = engine.get("quotes") if isinstance(engine, dict) else None
    out: IssuedQuotes = {}
    for item in items or []:
        key = tuple(item["key"])
        out[(key[0], key[1], key[2])] = IssuedQuote.from_json(item)
    return out


def _place_progress(slot: object) -> dict[str, object] | None:
    selected = getattr(slot, "selected", None)
    if selected is not None:
        label = selected.display_address.split(",")[0].strip() or selected.display_address
        return {"label": label, "resolved": True, "place_id": selected.id}
    raw = getattr(slot, "raw", None)
    return {"label": str(raw), "resolved": False, "place_id": None} if raw else None


def _respond(
    session: dict[str, object], call: CallSnapshot, booking: Booking | None, message: str
) -> dict[str, object]:
    handed_off = call.status in {CallStatus.HANDOFF_PENDING, CallStatus.HUMAN_ACTIVE}
    ended = call.end_request is EndRequest.CONFIRMED
    action = "HANDOFF" if handed_off else "END_SESSION" if ended else "ASK_USER" if _asks(call) else "RESPOND"
    lifecycle = "SUCCESS" if booking else "FAILED" if handed_off and (call.pickup.raw or call.destination.raw) else None
    pickup, destination = _place_progress(call.pickup), _place_progress(call.destination)
    vehicle = call.vehicle_id
    if pickup is None:
        missing = "pickup"
    elif destination is None:
        missing = "destination"
    elif not vehicle:
        missing = "vehicle_type"
    elif call.fare is None:
        missing = "fare_estimate"
    else:
        missing = None
    progress = {
        "pickup": pickup,
        "destination": destination,
        "vehicle_type": vehicle,
        "missing_field": missing,
        "fare_amount": call.fare.amount if call.fare else None,
        "currency": call.fare.currency if call.fare else None,
    }
    session.update(
        {
            "pickup": {"display_name": pickup["label"]} if pickup and pickup["resolved"] else None,
            "destination": {"display_name": destination["label"]} if destination and destination["resolved"] else None,
            "vehicle_type": vehicle,
            "confirmation_status": "pending" if call.status is CallStatus.READY_TO_BOOK else "not_requested",
            "booking_id": booking.id if booking else None,
            "booking_progress": progress,
            "booking_lifecycle_status": lifecycle,
            "current_workflow": "RIDE_BOOKING",
            "current_step": _STEP_BY_STATUS.get(call.status, "COLLECT_INTENT"),
            "handoff_triggered": handed_off,
        }
    )
    if ended:
        session["status"] = "ENDED"
    state = {
        key: session.get(key)
        for key in (
            "current_workflow",
            "current_step",
            "pickup",
            "destination",
            "vehicle_type",
            "confirmation_status",
            "booking_id",
            "handoff_id",
        )
    }
    state["booking_progress"] = progress
    state["booking_lifecycle_status"] = lifecycle
    return {
        "message_id": f"msg_{uuid4().hex[:10]}",
        "action": action,
        "message": message
        or (_HANDED_OFF_MESSAGE if handed_off else _BOOKED_MESSAGE if booking else _FALLBACK_MESSAGE),
        "state": state,
        "booking": {
            "booking_id": booking.id,
            "status": booking.status.value,
            "lifecycle_status": lifecycle,
            "estimated_fare": booking.fare.amount,
        }
        if booking
        else None,
    }


def _asks(call: CallSnapshot) -> bool:
    return call.status not in {CallStatus.COMPLETED, CallStatus.HANDOFF_PENDING, CallStatus.HUMAN_ACTIVE}


__all__ = ["ENGINE_KEY", "EngineTextService"]
