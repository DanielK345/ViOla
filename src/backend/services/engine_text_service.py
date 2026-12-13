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
from src.core.engine.domain import (
    AuthUser,
    Booking,
    CallSnapshot,
    CallStatus,
    EndRequest,
    HandoffReason,
    ScheduleKind,
    SlotKind,
    TranscriptEntry,
    UserRole,
)
from src.core.engine.snapshot_bridge import snapshot_from_call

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

    def _machine(
        self, session: dict[str, object], session_id: str
    ) -> tuple[RecordingSink, IssuedQuotes, ConversationMachine]:
        user_id = str(session.get("user_id") or "")
        sink = RecordingSink()
        restored, booking, transcript = _restore(session)
        issued = _restore_quotes(session)
        machine: ConversationMachine | None = None

        async def create_handoff(reason: str) -> str:
            snapshot = sink.snapshot or (machine.snapshot if machine is not None else None)
            bridged = (
                snapshot_from_call(
                    snapshot,
                    session_id=session_id,
                    booking=sink.booking,
                    handoff_id=str(session.get("handoff_id") or "") or None,
                )
                if snapshot is not None
                else None
            )
            bridge_data = bridged.model_dump(mode="json") if bridged is not None else None
            booking_state = {
                "pickup": bridge_data.get("pickup", {}).get("selected") if bridge_data else None,
                "destination": bridge_data.get("dropoff", {}).get("selected") if bridge_data else None,
                "vehicle_type": bridge_data.get("vehicle", {}).get("selected") if bridge_data else None,
                "quote": bridge_data.get("quote") if bridge_data else None,
                "confirmation_status": "confirmed"
                if snapshot and snapshot.status is CallStatus.READY_TO_BOOK
                else "not_requested",
                "booking": bridge_data.get("booking") if bridge_data else None,
            }
            record = await self._handoffs.create_handoff_durable(
                {
                    "session_id": session_id,
                    "reason": reason,
                    "reason_code": snapshot.handoff_reason.value
                    if snapshot and snapshot.handoff_reason
                    else "USER_REQUEST",
                    "summary": summarize_for_operator(snapshot) if snapshot else reason,
                    "queue": "GENERAL_OPERATOR",
                    "context_snapshot": {
                        "snapshot": bridge_data,
                        "booking_state": booking_state,
                        "transcript": [entry.model_dump(mode="json") for entry in machine.transcript]
                        if machine is not None
                        else [],
                    },
                }
            )
            session["handoff_id"] = record["handoff_id"]
            return json.dumps({"status": "pending", "handoff_id": record["handoff_id"]})

        machine = ConversationMachine(
            call_id=session_id,
            actor=AuthUser(id=user_id, role=UserRole.CUSTOMER, display_name="Khách", phone=None),
            tools=self._tools_factory(session_id, user_id, create_handoff, issued),  # type: ignore[arg-type]
            sink=sink,
            config=ConversationConfig(),
            started_at=int(time.time() * 1000),
            snapshot=restored,
            transcript=transcript,
        )
        sink.booking = booking
        return sink, issued, machine

    @staticmethod
    def _save(
        session: dict[str, object], sink: RecordingSink, issued: IssuedQuotes, machine: ConversationMachine
    ) -> None:
        snapshot = machine.snapshot
        session["agent_state"] = {
            ENGINE_KEY: {
                "snapshot": snapshot.model_dump(mode="json"),
                "booking": sink.booking.model_dump(mode="json") if sink.booking else None,
                "quotes": [{"key": list(key), **quote.to_json()} for key, quote in issued.items()],
                "transcript": [entry.model_dump(mode="json") for entry in machine.transcript],
            }
        }

    @staticmethod
    def _response(
        session: dict[str, object], sink: RecordingSink, machine: ConversationMachine, *, delta_from: int
    ) -> dict[str, object]:
        snapshot = machine.snapshot
        response = _respond(session, snapshot, sink.booking, " ".join(sink.spoken))
        response["snapshot"] = snapshot.model_dump(mode="json")
        response["transcript_entries"] = [entry.model_dump(mode="json") for entry in machine.transcript[delta_from:]]
        response["booking_detail"] = sink.booking.model_dump(mode="json") if sink.booking else None
        return response

    async def start(self, session: dict[str, object], session_id: str) -> dict[str, object]:
        """Start the server-owned call and publish its initial greeting/snapshot."""
        sink, issued, machine = self._machine(session, session_id)
        before = len(machine.transcript)
        if not machine.transcript:
            await machine.start()
        self._save(session, sink, issued, machine)
        return self._response(session, sink, machine, delta_from=before)

    async def handle(
        self,
        session: dict[str, object],
        session_id: str,
        text: str,
        confidence: float | None = None,
    ) -> dict[str, object]:
        """Apply one customer turn to ``session`` and return the updated read model."""
        sink, issued, machine = self._machine(session, session_id)
        if not machine.transcript:
            await machine.start()
            sink.spoken.clear()  # the first reply is to the user's actual utterance
        before = len(machine.transcript)
        await machine.submit_utterance(text, confidence)
        self._save(session, sink, issued, machine)
        return self._response(session, sink, machine, delta_from=before)

    async def command(
        self, session: dict[str, object], session_id: str, command: dict[str, object]
    ) -> tuple[dict[str, object], bool]:
        """Apply a typed UI action through the same guarded state machine."""
        sink, issued, machine = self._machine(session, session_id)
        if not machine.transcript:
            await machine.start()
            sink.spoken.clear()
        before = len(machine.transcript)
        kind = str(command["type"])
        if kind == "slot.choose":
            applied = await machine.choose_candidate(SlotKind(str(command["slot"])), str(command["candidate_id"]))
        elif kind == "slot.confirm":
            applied = await machine.confirm_slot(SlotKind(str(command["slot"])))
        elif kind == "slot.reject":
            applied = await machine.reject_slot(SlotKind(str(command["slot"])))
        elif kind == "vehicle.choose":
            applied = await machine.choose_vehicle(str(command["vehicle_id"]))
        elif kind == "schedule.choose":
            applied = await machine.choose_schedule(
                ScheduleKind(str(command["kind"])),
                str(command["text"]) if command.get("text") is not None else None,
            )
        elif kind == "booking.confirm":
            applied = await machine.confirm_booking()
        elif kind == "handoff.request":
            reason = HandoffReason(str(command.get("reason") or "CUSTOMER_REQUESTED"))
            applied = await machine.escalate(reason)
        else:  # defensive if this service is called without the request DTO
            raise ValueError("Lệnh hội thoại không được hỗ trợ")
        self._save(session, sink, issued, machine)
        return self._response(session, sink, machine, delta_from=before), applied


def _restore(
    session: dict[str, object],
) -> tuple[CallSnapshot | None, Booking | None, list[TranscriptEntry]]:
    raw = session.get("agent_state")
    engine = raw.get(ENGINE_KEY) if isinstance(raw, dict) else None
    if not isinstance(engine, dict) or not engine.get("snapshot"):
        return None, None, []
    booking = Booking.model_validate(engine["booking"]) if engine.get("booking") else None
    transcript = engine.get("transcript")
    restored_transcript = [
        entry for entry in (transcript if isinstance(transcript, list) else []) if isinstance(entry, dict)
    ]
    return (
        CallSnapshot.model_validate(engine["snapshot"]),
        booking,
        [TranscriptEntry.model_validate(entry) for entry in restored_transcript],
    )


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
