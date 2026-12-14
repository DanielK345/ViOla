"""``ConversationSink`` implementations: one that talks to the room, one that only records."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from livekit.agents import AgentSession

from src.core.domain.quote import BookingResult
from src.core.domain.support import PostBookingSupportState
from src.core.engine.conversation.recording import RecordingSink
from src.core.engine.domain import Booking, CallSnapshot
from src.core.engine.snapshot_bridge import snapshot_from_call
from src.voice_agent.booking_core.legacy_projection import project_call_onto_draft
from src.voice_agent.persistence import VoiceStateConflictError, VoiceStateStore
from src.voice_agent.session_data import AloSMSessionData

logger = logging.getLogger(__name__)

BOOKING_STATE_V2_TOPIC = "alosm.booking_state.v2"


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
        #: Everything this call has asked the session to say and that may not have finished playing.
        self._pending_speech: list[Any] = []

    async def speak(self, text: str, *, filler: bool = False) -> None:
        await super().speak(text, filler=filler)
        # Queue the speech; awaiting its playout would stall the turn the engine is still handling.
        handle = self._session.say(text, allow_interruptions=True)
        if handle is not None:
            self._pending_speech = [pending for pending in self._pending_speech if not pending.done()]
            self._pending_speech.append(handle)

    def cancel_stale_speech(self) -> int:
        """Drop what the agent had queued before the customer spoke over it.

        LiveKit interrupts the sentence that is *playing* when the customer
        talks, but not the ones queued behind it. An engine turn that said two
        things (a filler, then the answer) left the second to play after the
        customer had already moved on — the agent finished a question the
        customer had just answered. Called at the start of every customer turn,
        before the engine speaks again, so only the reply to what they actually
        said is heard. Returns how many sentences were dropped.
        """
        dropped = 0
        for handle in self._pending_speech:
            if handle.done() or getattr(handle, "interrupted", False):
                continue
            try:
                handle.interrupt(force=True)
            except RuntimeError:
                # The one speech that cannot be interrupted (an emergency message) keeps playing.
                continue
            dropped += 1
        self._pending_speech.clear()
        return dropped

    async def cancel_speech(self) -> None:
        """The customer asked, from the screen, for the agent to stop talking (``tts.cancel``)."""
        self.cancel_stale_speech()
        try:
            await self._session.interrupt(force=True)
        except Exception:
            # Nothing was playing, or the session is closing. Either way the goal — silence — holds.
            logger.debug("tts.cancel: nothing to interrupt", exc_info=True)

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

    async def republish(self) -> None:
        """Publish the last snapshot again, e.g. after a provider failure changed ``last_failure``."""
        if self.snapshot is not None:
            await self._publish(self.snapshot)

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
            handoff=self._userdata.handoff,
            failure=self._userdata.last_failure,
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
