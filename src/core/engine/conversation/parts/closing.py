"""Handoff, hang-up, repeat and self-introduction handling."""

from __future__ import annotations

import logging

from src.core.engine.conversation import prompts
from src.core.engine.conversation.flow import next_action, resting_status, summarize_for_operator
from src.core.engine.domain import (
    CallStatus,
    EndRequest,
    EngineError,
    HandoffPayload,
    HandoffReason,
    TranscriptRole,
)
from src.core.engine.domain.tools import (
    RequestHandoffInput,
)
from src.core.nlu.affirmation import detect_affirmation
from src.core.nlu.closing import detect_cancel_ride_request, detect_end_call_request
from src.core.nlu.confirmation import accepts_handoff_offer, declines_handoff_offer
from src.core.nlu.intent import SelfIntroKind

logger = logging.getLogger("alosm.engine")


class ClosingMixin:
    """Handoff, hang-up, repeat and self-introduction handling."""

    async def escalate(self, reason: HandoffReason, *, say: str | None = None) -> bool:
        """Hand the call to an operator, optionally saying why first.

        ``say`` exists for the failures the gateway detects rather than the
        machine — a recognition stream that will not come back. The transfer
        alone is not an explanation: from the caller's side ViOla simply
        stopped answering, and a reason said out loud is the difference
        between an outage and being ignored.
        """
        async with self._lock:
            if say is not None and not self._handed_off:
                await self._say(say)
            return await self._escalate(reason)

    async def mark_human_active(self) -> bool:
        """Publish the customer-facing transition after an operator accepts.

        The queue remains the authority for who owns the handoff. This only
        mirrors that accepted state into the deterministic call snapshot so the
        customer socket can safely enable its human-chat channel.
        """
        async with self._lock:
            if self._snapshot.status is CallStatus.HUMAN_ACTIVE:
                return False
            if self._snapshot.status is not CallStatus.HANDOFF_PENDING:
                return False
            await self._update(status=CallStatus.HUMAN_ACTIVE)
            return True

    async def _escalate(self, reason: HandoffReason) -> bool:
        if self._handed_off:
            return False
        # A hang-up question the agent asked is void once a human is coming:
        # the client would otherwise keep the dialog open over «giữ máy».
        snapshot = await self._update(
            status=CallStatus.HANDOFF_PENDING,
            handoff_reason=reason,
            end_request=EndRequest.NONE,
        )
        await self._append(TranscriptRole.SYSTEM, prompts.HANDOFF_STARTING)
        # Answered before the queue is written, not after. The write is the slow
        # part — two inserts against PostgreSQL — and a caller who has just
        # asked for a person and hears nothing assumes the line is dead. If the
        # write then fails, ``HANDOFF_FAILED`` follows and corrects it, which
        # reads better than silence followed by an apology.
        #
        # Which of the two is said depends on whether anybody is there to pick
        # up. Asking costs nothing — it is a set of open sockets, no I/O — so it
        # fits inside the same reason the acknowledgement comes first, and it
        # keeps ViOla from promising a connection nobody can make. `None` is
        # "cannot tell", which is not the same as "nobody": say the usual line.
        available = self._tools.operators_available()
        await self._say(prompts.HANDOFF_NO_OPERATOR if available == 0 else prompts.HANDOFF_HOLD)

        payload = HandoffPayload(
            call_id=snapshot.call_id,
            customer_phone_masked=snapshot.customer_phone_masked,
            # From the authenticated actor, never from the snapshot: the
            # operator's booking is attributed to the person who actually held
            # this call, and the client never gets to name someone else.
            customer_id=self._actor.id,
            reason=reason,
            intent=snapshot.intent,
            intent_confidence=snapshot.intent_confidence,
            last_stt_confidence=snapshot.last_stt_confidence,
            pickup=snapshot.pickup,
            destination=snapshot.destination,
            schedule=snapshot.schedule,
            summary=summarize_for_operator(snapshot),
            transcript=self.transcript,
            transcript_cursor=len(self._transcript),
            created_at=self._tick(),
        )
        try:
            result = await self._tools.request_handoff(RequestHandoffInput(payload=payload))
        except EngineError:
            await self._update(status=CallStatus.FAILED, last_error="Không chuyển được tổng đài viên.")
            await self._say(prompts.HANDOFF_FAILED)
            return True

        await self._sink.handed_off(result.entry)
        return True

    def _failures_reached(self, count: int) -> bool:
        """Has the same request failed often enough to suggest a person?"""
        return count >= self._config.handoff_offer_after_failures

    async def _offer_handoff(self, reason: HandoffReason) -> None:
        """*Suggest* an operator. Nothing is transferred until the customer says yes.

        This is what an unresolved request ends in once it has failed more than
        twice — not a transfer. The failure counters are left as they are until
        the answer arrives, so a customer who ignores the question and just tries
        again is not asked a second time on the very next miss.
        """
        await self._update(handoff_offer=reason)
        await self._say(prompts.HANDOFF_OFFER)

    async def _resolve_handoff_offer(self, utterance: str) -> bool:
        """Answer the pending offer. True when the turn is spent.

        Yes transfers. A no, or "thử lại", clears the offer *and the failure
        counts* — another three misses are needed before it is made again — and
        the question that was being asked is asked again. A turn that is neither
        (the customer simply tried again, with an address) clears the offer and
        is handed on to the ordinary path: they have moved on, and what they
        said is the best answer there is.
        """
        offer = self._snapshot.handoff_offer
        if offer is None:
            return False

        if accepts_handoff_offer(utterance):
            await self._take_handoff_offer(offer)
            return True

        await self._clear_handoff_offer()
        if declines_handoff_offer(utterance):
            await self._say(prompts.HANDOFF_OFFER_DECLINED)
            await self._prompt_next()
            return True
        return False

    async def _take_handoff_offer(self, offer: HandoffReason) -> None:
        await self._update(handoff_offer=None)
        await self._escalate(offer)

    async def _clear_handoff_offer(self) -> None:
        await self._update(handoff_offer=None, clarification_attempts=0, intent_attempts=0, recognition_failures=0)

    async def answer_handoff_offer(self, accept: bool) -> bool:
        """The "Chuyển" and "Thử lại" buttons: the same answers as saying yes or no.

        False when there is no offer on the table — a stale button, or a second
        tap — so the caller can tell the customer instead of doing nothing.
        """
        async with self._lock:
            offer = self._snapshot.handoff_offer
            if offer is None or not self._accepting_commands:
                return False
            await self._append(TranscriptRole.CUSTOMER, prompts.CHOSE_HANDOFF if accept else prompts.CHOSE_RETRY)
            if accept:
                await self._take_handoff_offer(offer)
                return True
            await self._clear_handoff_offer()
            await self._say(prompts.HANDOFF_OFFER_DECLINED)
            await self._prompt_next()
            return True

    async def resume_from_handoff(self) -> bool:
        """The "Quay lại trợ lý" button."""
        async with self._lock:
            return await self._resume_from_handoff()

    async def _resume_from_handoff(self) -> bool:
        """Leave the operator queue and carry on with the booking where it stood.

        Only while the call is *waiting*. Once an operator has accepted, the
        conversation is theirs and the customer cannot take it back from here;
        the queue is asked first and has the last word, because an operator may
        accept in the moment between the tap and the check.
        """
        if self._snapshot.status is not CallStatus.HANDOFF_PENDING:
            return False
        if self._cancel_handoff is None:
            await self._say(prompts.RESUME_UNAVAILABLE)
            return True
        try:
            released = await self._cancel_handoff()
        except Exception:  # the queue is a remote dependency; never leave the customer in silence
            logger.exception("could not cancel the pending handoff")
            await self._say(prompts.RESUME_UNAVAILABLE)
            return True
        if not released:
            await self._say(prompts.RESUME_TAKEN)
            return True

        await self._clear_handoff_offer()
        await self._update(
            status=resting_status(next_action(self._snapshot)),
            handoff_reason=None,
            end_request=EndRequest.NONE,
        )
        await self._say(prompts.RESUMED_FROM_HANDOFF)
        await self._prompt_next()
        return True

    async def _closing_request(self, trimmed: str, confidence: float | None) -> bool:
        """The only turns a completed call still answers.

        Anything else is left alone: the ride is made, and re-opening the
        addresses it was created from would only mislead. But silence is not
        an acceptable answer to "hủy chuyến" — the caller has to be told,
        clearly, that the agent cannot cancel and a human will.
        """
        pending = self._snapshot.end_request is EndRequest.PENDING
        wants_end = detect_end_call_request(trimmed)
        wants_cancel = detect_cancel_ride_request(trimmed)
        if not (pending or wants_end or wants_cancel):
            return False

        await self._append(TranscriptRole.CUSTOMER, trimmed, confidence=confidence)
        if pending:
            return await self._resolve_end_request(trimmed)
        if wants_cancel:
            await self._say(prompts.CANCEL_RIDE_NEEDS_HUMAN)
            await self._escalate(HandoffReason.UNSUPPORTED_REQUEST)
            return True
        await self._ask_to_end()
        return True

    async def _ask_to_end(self) -> None:
        """Ask the hang-up question and wait for the next turn to answer it.

        The client is watching ``end_request`` and opens the same dialog the
        «Kết thúc gọi» button opens, so the answer can be spoken or tapped.
        Neither path hangs up from here: closing the socket and writing the
        call log are the browser's, and the server only says what it has
        decided (``EndRequest``).
        """
        self._question_before_end = self._last_said
        await self._update(end_request=EndRequest.PENDING)
        await self._say(prompts.end_call_confirm(has_booking=self._snapshot.trip_reference is not None))

    async def _resolve_end_request(self, utterance: str) -> bool:
        """Answer the pending hang-up question. True when the turn is spent.

        A turn that is neither yes nor no clears the question and is handed on
        to the ordinary path — the customer has plainly moved on, and the
        fail-safe direction for "shall I hang up?" is not to. What they said
        instead gets its usual answer, which is itself proof the call is still
        running.
        """
        answer = detect_affirmation(utterance)
        if answer is True:
            await self._say(prompts.END_CALL_GOODBYE)
            await self._update(end_request=EndRequest.CONFIRMED)
            return True
        if answer is False:
            await self._update(end_request=EndRequest.NONE)
            await self._say(prompts.END_CALL_DECLINED)
            # Back to whatever was being asked before, not to the question
            # about hanging up — `_say` above has already overwritten it.
            self._last_said = self._question_before_end
            await self._repeat_last_question()
            return True
        await self._update(end_request=EndRequest.NONE)
        self._last_said = self._question_before_end
        return False

    async def _repeat_last_question(self) -> None:
        """Say the previous agent line again, or ask afresh if there is none.

        Deliberately not ``_prompt_next()``: that recomputes the next action
        and, on a disambiguation, increments ``clarification_attempts`` — so a
        customer who asked to hear the options again would be spending the
        budget that decides when the call goes to a human.
        """
        if self._last_said:
            await self._say(self._last_said)
            return
        await self._prompt_next()

    async def _introduce(self, kind: SelfIntroKind) -> None:
        """Answer «ViOla là ai / làm được gì», then put the call back where it was.

        The intro deliberately ends on a statement rather than a question of
        its own. Asked at the top of a call a generic "anh chị đi đâu ạ?" would
        be fine; asked while ViOla is waiting for the car class it re-asks a
        slot the customer already filled. Saying the pending question again is
        right at every point in the call, and it is the same sentence "nhắc
        lại" would give.

        ``_last_said`` is restored around the intro so the *question* stays
        what "nhắc lại" repeats — otherwise the next one would say the
        introduction over again.
        """
        pending = self._last_said
        await self._say(
            prompts.SELF_INTRO_CAPABILITY if kind is SelfIntroKind.CAPABILITY else prompts.SELF_INTRO_IDENTITY
        )
        if pending == prompts.GREETING:
            # The one line that must not simply be repeated. "ViOla xin nghe"
            # is how the phone is answered, and hearing it a second time reads
            # as the call having restarted. This is also the likeliest place to
            # be asked who ViOla is — it is the first thing the caller hears.
            await self._say(prompts.ask_intent(1))
            return
        self._last_said = pending
        await self._repeat_last_question()
