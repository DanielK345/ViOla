"""Per-call owner of the conversation engine inside the LiveKit worker."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from typing import Literal

from src.backend.services.engine_tools import EngineTools
from src.core.commands import (
    BookingConfirm,
    Command,
    HandoffAcceptOffer,
    HandoffCancel,
    HandoffDeclineOffer,
    HandoffRequest,
    ScheduleChoose,
    SessionEnd,
    SlotChoose,
    SlotConfirm,
    SlotReject,
    TextInput,
    TtsCancel,
    VehicleChoose,
)
from src.core.engine.conversation.machine import ConversationConfig, ConversationMachine
from src.core.engine.conversation.recording import RecordingSink
from src.core.engine.domain import (
    AuthUser,
    Booking,
    CallSnapshot,
    EngineError,
    ErrorCode,
    HandoffReason,
    ScheduleKind,
    SlotKind,
    UserRole,
)
from src.core.engine.domain.tools import CreateBookingInput, RequestHandoffInput
from src.core.engine.snapshot_bridge import is_current_fingerprint, snapshot_from_call

logger = logging.getLogger(__name__)

Mode = Literal["shadow", "core"]
_SLOTS = {"pickup": SlotKind.PICKUP, "dropoff": SlotKind.DESTINATION, "destination": SlotKind.DESTINATION}


_VN = timezone(timedelta(hours=7))


_DAY_WORDS = {0: "hôm nay", 1: "ngày mai", 2: "ngày kia"}


def _pickup_text(pickup_at: str | None, now_ms: int) -> str | None:
    """Render an ISO pickup time as the customer would say it.

    The engine's schedule parser understands "hôm nay", "ngày mai" and "ngày kia" but
    ignores an explicit date, so a farther day returns None (reported as unapplied)
    rather than being booked for the wrong day.
    """

    if not pickup_at:
        return None
    try:
        when = datetime.fromisoformat(pickup_at).astimezone(_VN)
    except ValueError:
        return None
    today = datetime.fromtimestamp(now_ms / 1000, _VN).date()
    word = _DAY_WORDS.get((when.date() - today).days)
    return f"{when.hour} giờ {when.minute:02d} {word}" if word else None


class _ShadowTools:
    """Reads are real; anything with a side effect is refused so shadow can never book."""

    def __init__(self, inner: EngineTools) -> None:
        self._inner = inner

    def __getattr__(self, name: str):  # type: ignore[no-untyped-def]
        return getattr(self._inner, name)

    async def create_booking(self, payload: CreateBookingInput, **_: object):  # type: ignore[no-untyped-def]
        raise EngineError(ErrorCode.UNAVAILABLE, "shadow")

    async def request_handoff(self, payload: RequestHandoffInput):  # type: ignore[no-untyped-def]
        raise EngineError(ErrorCode.UNAVAILABLE, "shadow")


class CoreRuntime:
    """Creates or resumes one ``ConversationMachine`` and routes turns and UI commands to it."""

    def __init__(
        self,
        *,
        mode: Mode,
        call_id: str,
        user_id: str,
        display_name: str,
        phone_masked: str | None,
        tools: EngineTools,
        sink: RecordingSink,
        config: ConversationConfig | None = None,
        restored: dict[str, object] | None = None,
        now_ms: Callable[[], int] = lambda: int(time.time() * 1000),
        cancel_handoff: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        self.mode = mode
        self.sink = sink
        self._now_ms = now_ms
        actor = AuthUser(id=user_id, role=UserRole.CUSTOMER, display_name=display_name, phone=phone_masked)
        snapshot = None
        if restored and restored.get("snapshot"):
            snapshot = CallSnapshot.model_validate(restored["snapshot"])
            if restored.get("booking"):
                sink.booking = Booking.model_validate(restored["booking"])
        self.resumed = snapshot is not None
        self.machine = ConversationMachine(
            call_id=call_id,
            actor=actor,
            tools=_ShadowTools(tools) if mode == "shadow" else tools,  # type: ignore[arg-type]
            sink=sink,
            config=config or ConversationConfig(),
            started_at=now_ms(),
            now_ms=now_ms,
            snapshot=snapshot,
            cancel_handoff=cancel_handoff,
        )

    @property
    def snapshot(self) -> CallSnapshot:
        return self.machine.snapshot

    def handoff_context(self, *, session_id: str, recovered: bool = False) -> dict[str, object]:
        """What an operator needs to carry on: the latest published snapshot and the turns so far.

        Transcript text is already stored redacted by the engine; the backend redacts it again.
        """

        snapshot = snapshot_from_call(
            self.machine.snapshot, session_id=session_id, booking=self.sink.booking, recovered=recovered
        )
        return {
            "snapshot": snapshot.model_dump(mode="json"),
            "transcript": [
                {"role": entry.role.value, "text": entry.text, "at": entry.at}
                for entry in self.machine.transcript
                if entry.final
            ],
        }

    def export_state(self) -> dict[str, object]:
        """What survives a worker restart. Transcript text is deliberately not kept."""

        return {
            "snapshot": self.machine.snapshot.model_dump(mode="json"),
            "booking": self.sink.booking.model_dump(mode="json") if self.sink.booking else None,
        }

    async def start(self) -> bool:
        """Greet a new call. A resumed call is greeted by the legacy recovery path instead."""

        if self.resumed:
            return False
        return await self.machine.start()

    async def handle_turn(self, text: str, confidence: float | None = None) -> bool:
        """True when the engine consumed the turn; False hands it back to the LLM path."""

        self._drop_stale_speech()
        try:
            return await self.machine.submit_utterance(text, confidence)
        except EngineError:
            logger.exception("engine turn failed")
            return False

    def _drop_stale_speech(self) -> None:
        """A new customer turn supersedes whatever the agent had queued to say."""
        cancel = getattr(self.sink, "cancel_stale_speech", None)
        if cancel is not None:
            cancel()

    async def apply_command(self, command: Command) -> dict[str, object]:
        """Execute a UI command from the widget. Returns ``{"ok": bool, ...}`` for the RPC reply."""

        match command:
            case TextInput(text=text):
                self._drop_stale_speech()
                handled = await self.machine.submit_utterance(text, 1.0)
                return {"ok": handled}
            case TtsCancel():
                cancel = getattr(self.sink, "cancel_speech", None)
                if cancel is not None:
                    await cancel()
                return {"ok": True}
            case SessionEnd():
                return {"ok": True}
            case SlotChoose(slot=slot, place_id=place_id):
                return {"ok": await self.machine.choose_candidate(_SLOTS[slot], place_id)}
            case SlotConfirm(slot=slot):
                return {"ok": await self.machine.confirm_slot(_SLOTS[slot])}
            case SlotReject(slot=slot):
                return {"ok": await self.machine.reject_slot(_SLOTS[slot])}
            case VehicleChoose(vehicle_type=vehicle):
                return {"ok": await self.machine.choose_vehicle(vehicle)}
            case ScheduleChoose(kind=kind, pickup_at=pickup_at):
                if kind == "now":
                    return {"ok": await self.machine.choose_schedule(ScheduleKind.NOW)}
                return {
                    "ok": await self.machine.choose_schedule(
                        ScheduleKind.LATER, _pickup_text(pickup_at, self._now_ms())
                    )
                }
            case BookingConfirm(quote_fingerprint=fingerprint):
                # The customer confirmed the price they saw; refuse if the quote has moved since.
                if not is_current_fingerprint(self.machine.snapshot, fingerprint):
                    return {"ok": False, "error": "QUOTE_STALE"}
                return {"ok": await self.machine.confirm_booking()}
            case HandoffRequest():
                return {"ok": await self.machine.escalate(HandoffReason.CUSTOMER_REQUESTED)}
            case HandoffAcceptOffer():
                return {"ok": await self.machine.answer_handoff_offer(True)}
            case HandoffDeclineOffer():
                return {"ok": await self.machine.answer_handoff_offer(False)}
            case HandoffCancel():
                return {"ok": await self.machine.resume_from_handoff()}
        return {"ok": False, "error": "UNSUPPORTED"}
