"""What the machine needs from outside it: tools, sink and tuning."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol, TypeVar

from src.core.engine.domain import (
    SCHEDULE_NOW,
    AuthUser,
    Booking,
    CallSnapshot,
    CallStatus,
    QueueEntry,
    RideSchedule,
    ScheduleKind,
    SlotKind,
    TranscriptEntry,
)
from src.core.engine.domain.tools import (
    CreateBookingInput,
    CreateBookingOutput,
    ListVehiclesOutput,
    QuoteFareInput,
    QuoteFareOutput,
    RequestHandoffInput,
    RequestHandoffOutput,
    SearchAddressInput,
    SearchAddressOutput,
)

logger = logging.getLogger("alosm.engine")


#: Result of whatever `_say_if_slow` is waiting on.
T = TypeVar("T")


class ConversationTools(Protocol):
    """The only way this machine causes anything to happen."""

    async def search_address(self, payload: SearchAddressInput) -> SearchAddressOutput: ...
    async def list_vehicles(self) -> ListVehiclesOutput: ...
    async def quote_fare(self, payload: QuoteFareInput) -> QuoteFareOutput: ...
    async def create_booking(
        self,
        payload: CreateBookingInput,
        *,
        actor: AuthUser,
        client_idempotency_key: str | None = None,
    ) -> CreateBookingOutput: ...
    async def request_handoff(self, payload: RequestHandoffInput) -> RequestHandoffOutput: ...
    #: Not one of the five tools — an observation, not an action. ``None``
    #: means the caller cannot tell, which must never be read as "nobody".
    def operators_available(self) -> int | None: ...


class ConversationSink(Protocol):
    """Where published state goes. The gateway writes it to a WebSocket."""

    async def state_changed(self, snapshot: CallSnapshot) -> None: ...
    async def transcript_appended(self, entry: TranscriptEntry) -> None: ...
    #: ``filler`` đánh dấu câu nói chen vào để lấp im lặng trong lúc còn đang
    #: chờ (xem ``_say_if_slow``). Nó không phải câu trả lời, và bên nhận cần
    #: phân biệt được: đo «bao lâu tới khi khách nghe thấy tiếng» và đo «bao
    #: lâu tới khi khách nghe được câu trả lời» là hai câu hỏi khác nhau.
    async def speak(self, text: str, *, filler: bool = False) -> None: ...
    async def booked(self, booking: Booking) -> None: ...
    async def handed_off(self, entry: QueueEntry) -> None: ...


#: Which slot a read-back is waiting on, if any.
_AWAITING_SLOT = {
    CallStatus.CONFIRMING_PICKUP: SlotKind.PICKUP,
    CallStatus.CONFIRMING_DESTINATION: SlotKind.DESTINATION,
}


@dataclass(frozen=True, slots=True)
class ConversationConfig:
    """Tuning inputs. Environment-driven, never hard-coded (``AGENTS.md``)."""

    stt_confidence_threshold: float = 0.80
    intent_confidence_threshold: float = 0.80
    #: How many times the *same* request may fail before the agent suggests an
    #: operator. Three, i.e. "more than twice". The agent only suggests: the
    #: customer decides, and a "no" starts the count again.
    handoff_offer_after_failures: int = 3
    #: How long a lookup may run before the customer is told one is running.
    #: Not zero: with a fast provider the acknowledgement would be chatter on
    #: every turn. Not large either — silence is what it exists to prevent.
    thinking_filler_seconds: float = 0.4
    #: How many accepted customer turns a session may take before the call is
    #: handed to an operator. Bounds a stuck or abusive call.
    max_turns_per_session: int = 20
    #: Scan each accepted turn for prompt injection before it reaches a model.
    injection_scan_enabled: bool = True
    #: Refuse requests outside the ride-booking / fare-quote domain with a fixed
    #: message instead of re-asking or reading them as a booking.
    scope_guard_enabled: bool = True


#: How many times the scheduling question is asked before the ride falls back to
#: an immediate one. Three phrasings exist; a fourth ask would be the first one
#: again.
_MAX_SCHEDULE_ASKS = 3


def _immediately() -> RideSchedule:
    return RideSchedule(kind=ScheduleKind.NOW, display=SCHEDULE_NOW)
