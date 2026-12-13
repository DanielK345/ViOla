"""``ConversationSink`` implementations: one that talks to the room, one that only records."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from livekit.agents import AgentSession

from src.core.domain.quote import BookingResult
from src.core.domain.support import PostBookingSupportState
from src.core.engine.domain import Booking, CallSnapshot, QueueEntry, TranscriptEntry
from src.core.engine.snapshot_bridge import snapshot_from_call
from src.voice_agent.booking_core.legacy_projection import project_call_onto_draft
from src.voice_agent.persistence import VoiceStateConflictError, VoiceStateStore
from src.voice_agent.session_data import AloSMSessionData

logger = logging.getLogger(__name__)

BOOKING_STATE_V2_TOPIC = "alosm.booking_state.v2"


class RecordingSink:
    """Shadow mode: remember what the engine would have done, do none of it."""

    def __init__(self) -> None:
        self.snapshot: CallSnapshot | None = None
        self.spoken: list[str] = []
        self.booking: Booking | None = None
        self.handoff: QueueEntry | None = None

    async def state_changed(self, snapshot: CallSnapshot) -> None:
        self.snapshot = snapshot

    async def transcript_appended(self, entry: TranscriptEntry) -> None:  # noqa: ARG002
        return None

    async def speak(self, text: str, *, filler: bool = False) -> None:
        if not filler:
            self.spoken.append(text)

    async def booked(self, booking: Booking) -> None:
        self.booking = booking

    async def handed_off(self, entry: QueueEntry) -> None:
        self.handoff = entry


class LiveKitSink(RecordingSink):
    """Core mode: speak through the session, publish snapshot v2, persist ``core_state``."""

    def __init__(
        self,
        *,
        session: AgentSession[AloSMSessionData],
        userdata: AloSMSessionData,
        state_store: VoiceStateStore,
        export_state: Callable[[], dict[str, object]],
        publish_legacy: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        super().__init__()
        self._session = session
        self._userdata = userdata
        self._state_store = state_store
        self._export_state = export_state
        self._publish_legacy = publish_legacy

    async def speak(self, text: str, *, filler: bool = False) -> None:
        await super().speak(text, filler=filler)
        # Queue the speech; awaiting its playout would stall the turn the engine is still handling.
        self._session.say(text, allow_interruptions=True)

    async def state_changed(self, snapshot: CallSnapshot) -> None:
        await super().state_changed(snapshot)
        project_call_onto_draft(self._userdata.booking_draft, snapshot, self._booking_result())
        await self._persist()
        await self._publish(snapshot)
        if self._publish_legacy is not None:
            await self._publish_legacy()

    async def booked(self, booking: Booking) -> None:
        await super().booked(booking)
        result = self._booking_result()
        assert result is not None
        # The post-booking tools (status, cancel, driver request) read the legacy draft.
        self._userdata.booking_draft.booking = result
        self._userdata.post_booking_support = PostBookingSupportState.for_booking(result)
        if self.snapshot is not None:
            # The booking lands after the last state change, so re-project to show it as confirmed.
            project_call_onto_draft(self._userdata.booking_draft, self.snapshot, result)
            if self._publish_legacy is not None:
                await self._publish_legacy()

    def _booking_result(self) -> BookingResult | None:
        booking = self.booking
        if booking is None:
            return None
        return BookingResult(
            booking_id=booking.id,
            status=booking.status.value,
            estimated_fare=booking.fare.amount,
            currency=booking.fare.currency,
            eta_minutes=booking.fare.eta_minutes,
        )

    async def _publish(self, snapshot: CallSnapshot) -> None:
        payload = snapshot_from_call(
            snapshot,
            session_id=self._userdata.app_session_id,
            booking=self.booking,
            handoff_id=self.handoff.id if self.handoff else None,
            recovered=self._userdata.recovered,
        ).model_dump_json()
        try:
            await self._session.room_io.room.local_participant.publish_data(
                payload, reliable=True, topic=BOOKING_STATE_V2_TOPIC
            )
        except Exception:
            # A browser that dropped mid-turn must not break the call.
            logger.exception("failed to publish booking state v2")

    async def _persist(self) -> None:
        self._userdata.core_state = self._export_state()
        try:
            await self._state_store.save(self._userdata)
        except VoiceStateConflictError:
            logger.warning("core_state not saved: session advanced elsewhere session=%s", self._userdata.app_session_id)
