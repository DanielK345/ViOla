"""The conversation state machine.

Server-side port of what ``web-v2/src/voice/use-call.ts`` used to drive in the
browser. After CP2 the browser holds no conversation logic: it sends commands
and renders the snapshot this machine publishes
(``docs/claude-mvp-demo-guide.md`` §11.7).

Two rules shape everything here:

* the machine owns the state, so ``confirmed`` is set by a customer command
  arriving at the server, never asserted by a client payload;
* every side effect leaves through :class:`ConversationTools`, so the machine
  is exercised end-to-end in tests with fake providers and no socket.

Dependency direction: this package imports ``src.core.engine.domain`` only. The API layer
satisfies :class:`ConversationTools` structurally.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol, TypeVar

from src.core.engine.conversation.flow import ActionKind, next_action, read_back, summarize_for_operator
from src.core.engine.domain import (
    SCHEDULE_NOW,
    AddressSlot,
    AuthUser,
    Booking,
    CallSnapshot,
    CallStatus,
    EndRequest,
    HandoffPayload,
    HandoffReason,
    Intent,
    QueueEntry,
    RideSchedule,
    ScheduleKind,
    SlotKind,
    TranscriptEntry,
    TranscriptRole,
    ViolaError,
    booking_blockers,
    redact_text,
    reject_slot,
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
from src.core.engine.guardrails import InjectionScanner, is_out_of_scope
from src.core.nlu.address_extraction import address_or_none
from src.core.nlu.affirmation import detect_affirmation
from src.core.nlu.closing import detect_cancel_ride_request, detect_end_call_request, detect_repeat_request
from src.core.nlu.intent import SelfIntroKind, classify_intent, detect_handoff_request, detect_self_introduction_request

from . import prompts
from .extraction import Extraction, Extractor, KeywordExtractor
from .schedule import named_time_window, parse_schedule

logger = logging.getLogger("viola")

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
    max_recognition_failures: int = 3
    max_address_clarifications: int = 3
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


class ConversationMachine:
    def __init__(
        self,
        *,
        call_id: str,
        actor: AuthUser,
        tools: ConversationTools,
        sink: ConversationSink,
        config: ConversationConfig,
        started_at: int,
        extractor: Extractor | None = None,
        # A pickup time is the one thing here that needs the real clock:
        # `_tick` is a counter, deliberately not a wall clock, and "8 giờ"
        # cannot be resolved against a counter. Injected so tests pin an
        # hour instead of depending on when they run.
        now_ms: Callable[[], int] | None = None,
        snapshot: CallSnapshot | None = None,
        transcript: list[TranscriptEntry] | None = None,
    ) -> None:
        self._tools = tools
        # Reading a turn is the only place a model may participate; deciding
        # what happens next never is.
        self._extractor = extractor or KeywordExtractor()
        self._sink = sink
        self._config = config
        self._actor = actor
        self._now_ms = now_ms or (lambda: int(time.time() * 1000))
        self._snapshot = snapshot or CallSnapshot(
            call_id=call_id,
            customer_phone_masked=actor.phone or "",
            started_at=started_at,
        )
        self._transcript = list(transcript or [])
        self._sequence = len(self._transcript)
        # Survives a resumed call: the reconnecting customer who asks "nhắc
        # lại" first should hear what was already said, not a re-derived
        # question.
        self._last_said = next(
            (entry.text for entry in reversed(self._transcript) if entry.role is TranscriptRole.AGENT),
            "",
        )
        #: The question that was on the table when a hang-up was asked about,
        #: so declining it resumes the booking instead of the confirmation.
        self._question_before_end = ""
        self._clock = max([self._snapshot.started_at, *(entry.at for entry in self._transcript)])
        # Commands arrive over a socket and may overlap. Serializing them is
        # what keeps "check then act" honest — two confirmations racing must
        # not both see an unconfirmed slot.
        self._lock = asyncio.Lock()
        self._started = snapshot is not None

    # ── read model ──────────────────────────────────────────────────────────

    @property
    def snapshot(self) -> CallSnapshot:
        return self._snapshot

    @property
    def transcript(self) -> list[TranscriptEntry]:
        return list(self._transcript)

    # ── internals ───────────────────────────────────────────────────────────

    def _tick(self) -> int:
        """Monotonic timestamps without a wall clock, so tests stay deterministic."""
        self._clock += 1
        return self._clock

    async def _update(self, **patch: object) -> CallSnapshot:
        self._snapshot = self._snapshot.model_copy(update={**patch, "version": self._snapshot.version + 1})
        await self._sink.state_changed(self._snapshot)
        return self._snapshot

    async def _append(
        self,
        role: TranscriptRole,
        text: str,
        *,
        confidence: float | None = None,
    ) -> TranscriptEntry:
        self._sequence += 1
        entry = TranscriptEntry(
            id=f"t{self._sequence}",
            role=role,
            # Transcripts are PII: only the redacted form is ever stored or sent.
            text=redact_text(text),
            at=self._tick(),
            final=True,
            confidence=confidence,
        )
        self._transcript.append(entry)
        await self._sink.transcript_appended(entry)
        return entry

    async def _say(self, text: str, *, filler: bool = False) -> None:
        #: Held so "nhắc lại" can repeat the exact sentence the customer
        #: missed. Re-deriving the question instead would drift: the
        #: disambiguation prompt lists candidates, and rebuilding it costs a
        #: clarification attempt the customer did not spend.
        self._last_said = text
        await self._append(TranscriptRole.AGENT, text)
        await self._sink.speak(text, filler=filler)

    def _slot(self, slot: SlotKind) -> AddressSlot:
        return getattr(self._snapshot, slot.value)

    async def _set_slot(self, slot: SlotKind, value: AddressSlot) -> None:
        await self._update(**{slot.value: value})

    @property
    def _handed_off(self) -> bool:
        return self._snapshot.status in (CallStatus.HANDOFF_PENDING, CallStatus.HUMAN_ACTIVE)

    @property
    def _accepting_commands(self) -> bool:
        """False once the call is no longer the agent's to change.

        After a handoff the operator owns the conversation, and the payload
        they are reading was captured at that moment; letting the customer's
        client keep confirming slots would move the state out from under them.
        After completion there is a ride, and editing the addresses it was
        created from would only be misleading.
        """
        return not self._handed_off and self._snapshot.status is not CallStatus.COMPLETED

    # ── lifecycle ───────────────────────────────────────────────────────────

    async def start(self) -> bool:
        """US-01: greet within two seconds of the connected session."""
        async with self._lock:
            if self._started:
                return False
            self._started = True
            await self._update(status=CallStatus.CONNECTING)
            await self._update(status=CallStatus.GREETING)
            await self._say(prompts.GREETING)
            await self._update(status=CallStatus.COLLECTING_INTENT)
            return True

    # ── handoff ─────────────────────────────────────────────────────────────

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
        except ViolaError:
            await self._update(status=CallStatus.FAILED, last_error="Không chuyển được tổng đài viên.")
            await self._say(prompts.HANDOFF_FAILED)
            return True

        await self._sink.handed_off(result.entry)
        return True

    # ── ending the call ─────────────────────────────────────────────────────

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

    # ── prompting ───────────────────────────────────────────────────────────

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

    async def _prompt_next(self) -> None:
        action = next_action(self._snapshot)

        if action.kind is ActionKind.ASK_INTENT:
            await self._update(status=CallStatus.COLLECTING_INTENT)
            await self._say(prompts.ask_intent(self._snapshot.intent_attempts))
            return

        if action.kind is ActionKind.ASK_PICKUP:
            await self._update(status=CallStatus.COLLECTING_PICKUP)
            await self._say(prompts.ASK_PICKUP)
            return

        if action.kind is ActionKind.ASK_DESTINATION:
            await self._update(status=CallStatus.COLLECTING_DESTINATION)
            await self._say(prompts.ASK_DESTINATION)
            return

        if action.kind is ActionKind.DISAMBIGUATE and action.slot is not None:
            await self._update(
                status=(
                    CallStatus.COLLECTING_PICKUP
                    if action.slot is SlotKind.PICKUP
                    else CallStatus.COLLECTING_DESTINATION
                ),
                clarification_attempts=self._snapshot.clarification_attempts + 1,
            )
            if self._snapshot.clarification_attempts > self._config.max_address_clarifications:
                await self._escalate(HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED)
                return
            options = [c.display_address for c in self._slot(action.slot).candidates]
            await self._say(prompts.disambiguate(options))
            return

        if action.kind is ActionKind.CONFIRM and action.slot is not None:
            selected = self._slot(action.slot).selected
            if selected is None:
                return
            await self._update(
                status=(
                    CallStatus.CONFIRMING_PICKUP
                    if action.slot is SlotKind.PICKUP
                    else CallStatus.CONFIRMING_DESTINATION
                )
            )
            await self._say(read_back(action.slot, selected))
            return

        if action.kind is ActionKind.ASK_VEHICLE:
            await self._say(prompts.ASK_VEHICLE)
            return

        if action.kind is ActionKind.ASK_SCHEDULE:
            await self._ask_schedule()
            return

        if action.kind is ActionKind.READY:
            await self._quote_and_offer()

    async def _quote_and_offer(self) -> None:
        snapshot = self._snapshot
        pickup, destination = snapshot.pickup.selected, snapshot.destination.selected
        if pickup is None or destination is None or not snapshot.vehicle_id:
            return

        await self._update(status=CallStatus.READY_TO_BOOK)
        try:
            result = await self._tools.quote_fare(
                QuoteFareInput(pickup=pickup, destination=destination, vehicle_id=snapshot.vehicle_id)
            )
        except ViolaError:
            await self._update(last_error="Không lấy được giá cước.")
            # Why, then who — see ``prompts.FARE_LOOKUP_DOWN``. The customer
            # has just picked a car and is waiting for a number; a silent
            # transfer reads as ViOla having given up on them.
            await self._say(prompts.FARE_LOOKUP_DOWN)
            await self._escalate(HandoffReason.TOOL_FAILURE)
            return

        quote = result.quote
        await self._update(fare=quote)
        amount = prompts.format_vnd(quote.amount)
        if snapshot.intent is Intent.FARE_ESTIMATE:
            await self._say(prompts.fare_estimate(amount, quote.distance_km))
            return
        schedule = self._snapshot.schedule
        if schedule is not None and schedule.kind is ScheduleKind.LATER:
            await self._say(prompts.ready_to_book_scheduled(amount, schedule.display, quote.vehicle_label))
            return
        await self._say(prompts.ready_to_book(amount, quote.eta_minutes, quote.vehicle_label))

    # ── slot resolution ─────────────────────────────────────────────────────

    async def _lookup(self, raw: str) -> SearchAddressOutput | ViolaError:
        """The slow half of resolving a slot: network only, no state.

        Separated so two addresses can be looked up at once. Applying the
        results stays sequential — running the whole of ``_resolve_slot``
        concurrently would let two coroutines interleave transcript appends and
        snapshot versions, and the customer would see their turn out of order.
        """
        try:
            return await self._tools.search_address(SearchAddressInput(query=raw))
        except ViolaError as error:
            return error

    async def _apply_lookup(self, slot: SlotKind, raw: str, outcome: SearchAddressOutput | ViolaError) -> None:
        if isinstance(outcome, ViolaError):
            await self._update(last_error="Dịch vụ tìm địa chỉ không phản hồi.")
            # Reached only when the map provider *and* its fallback are both
            # down (``FallbackGeocoder``), so there is nothing left to retry —
            # but the customer has just read out an address and is owed a
            # reason before the line changes hands.
            await self._say(prompts.ADDRESS_LOOKUP_DOWN)
            await self._escalate(HandoffReason.TOOL_FAILURE)
            return

        candidates = outcome.candidates
        # Exactly one candidate is a selection, not a confirmation: the customer
        # still has to accept the read-back before it can be booked.
        selected = candidates[0] if len(candidates) == 1 else None
        await self._set_slot(slot, AddressSlot(raw=raw, candidates=candidates, selected=selected, confirmed=False))

        if candidates:
            return

        attempts = self._snapshot.clarification_attempts + 1
        await self._update(clarification_attempts=attempts)
        if attempts > self._config.max_address_clarifications:
            await self._escalate(HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED)
            return
        await self._say(prompts.address_not_found(raw))

    async def _say_if_slow(self, work: Awaitable[T]) -> T:
        """Await ``work``, telling the customer if it is taking a while.

        A measured call spent 6566 ms inside address lookups, during which the
        caller heard nothing at all — against a PRD budget of 2.5 s end to end
        at p95. This does not make the lookup faster; it stops the silence,
        which is the part the customer experiences.
        """
        task = asyncio.ensure_future(work)
        done, _ = await asyncio.wait({task}, timeout=self._config.thinking_filler_seconds)
        if not done:
            await self._say(prompts.LOOKING_UP_ADDRESS, filler=True)
        return await task

    # ── customer turn ───────────────────────────────────────────────────────

    async def submit_utterance(self, text: str, confidence: float | None = None) -> bool:
        """One customer turn, from speech or from the manual-input fallback.

        ``confidence`` is ``None`` when no recognizer produced a score — typed
        input, or a provider that does not report one (ADR 0002). A missing
        score is not treated as a low score: guessing either way would either
        escalate every typed turn or silently disable the low-confidence guard.
        """
        trimmed = text.strip()
        if not trimmed:
            return False

        async with self._lock:
            if not self._accepting_commands:
                # One narrow exception. This gate exists to stop *slot edits*
                # on a call that is no longer the agent's to change — and it
                # was catching «hủy chuyến» along with them, so a customer who
                # said it right after booking got no reply at all. A finished
                # call still answers a request to cancel or to hang up.
                #
                # A handed-off call keeps blocking everything: an operator owns
                # the conversation, and ViOla must not talk over them.
                if self._handed_off:
                    return False
                return await self._closing_request(trimmed, confidence)

            await self._append(TranscriptRole.CUSTOMER, trimmed, confidence=confidence)
            await self._update(last_stt_confidence=confidence)

            # Turn ceiling. Every accepted utterance counts — including the
            # ones that were not understood — so a call that keeps failing
            # still cannot run forever. The customer is not stranded: the
            # ceiling escalates to a human, it does not hang up.
            turns = self._snapshot.turns + 1
            await self._update(turns=turns)
            if turns > self._config.max_turns_per_session:
                await self._escalate(HandoffReason.TURN_LIMIT_EXCEEDED)
                return True

            # Prompt injection. A crafted turn is handed to an operator rather
            # than ever reaching a model; the fail-safe is escalation, not
            # silence (``src.core.engine.guardrails``). The reason is a fixed label, not
            # customer content, so it is safe to log.
            if self._config.injection_scan_enabled:
                scan = InjectionScanner().scan(trimmed)
                if scan.flagged:
                    logger.warning(
                        "guardrails.injection",
                        extra={"viola_fields": {"reason": scan.reason}},
                    )
                    await self._escalate(HandoffReason.SUSPECTED_INJECTION)
                    return True

            if confidence is not None and confidence < self._config.stt_confidence_threshold:
                failures = self._snapshot.recognition_failures + 1
                await self._update(recognition_failures=failures)
                if failures >= self._config.max_recognition_failures:
                    await self._escalate(HandoffReason.REPEATED_RECOGNITION_FAILURE)
                    return True
                await self._say(prompts.not_understood(failures - 1))
                return True

            if detect_handoff_request(trimmed):
                await self._escalate(HandoffReason.CUSTOMER_REQUESTED)
                return True

            # "Nhắc lại giúp tôi" is a request, not an answer. Before this
            # guard existed it fell through to the extractor and then to the
            # geocoder, which answered a request to repeat with a band —
            # "Ban nhạc Lai Anh Thuận" — and set it as the pickup. Repeating
            # costs a turn, so the turn ceiling above still ends a call that
            # can only ask for repeats; it costs no recognition failure,
            # because nothing failed to be recognised.
            if detect_repeat_request(trimmed):
                await self._repeat_last_question()
                return True

            # A hang-up question is on the table; this turn answers it.
            # Placed after the repeat guard on purpose, so "nhắc lại" during
            # the question re-says the question rather than being read as an
            # unclear answer to it.
            if self._snapshot.end_request is EndRequest.PENDING:
                if await self._resolve_end_request(trimmed):
                    return True

            # "Kết thúc cuộc gọi" and — before a ride exists — "hủy chuyến"
            # are the same request: stop here. Neither is obeyed on the spot.
            # Hanging up is one-way (the socket closes, the log is written, a
            # half-finished booking cannot be resumed), so the voice path gets
            # the confirmation the button has always had.
            if detect_end_call_request(trimmed) or (
                detect_cancel_ride_request(trimmed) and self._snapshot.trip_reference is None
            ):
                await self._ask_to_end()
                return True

            # Cancelling a ride that exists is a different request, and not
            # one this agent can carry out — see
            # ``detect_cancel_ride_request``. A human does it.
            if detect_cancel_ride_request(trimmed):
                await self._say(prompts.CANCEL_RIDE_NEEDS_HUMAN)
                await self._escalate(HandoffReason.UNSUPPORTED_REQUEST)
                return True

            # "Bạn là ai" / "làm được gì" is the one question outside booking
            # and fare that ViOla should answer rather than refuse — the scope
            # guard would otherwise say "tôi chỉ hỗ trợ đặt xe", which is both
            # a refusal and, awkwardly, the answer.
            #
            # The gate is the *turn's* own classification, not the snapshot's
            # as the scope guard uses: "đặt xe đi Hồ Gươm, mà bạn là ai" is a
            # booking and must reach the extractor, while a bare "bạn là ai"
            # halfway through a booking should still get an answer instead of
            # being geocoded. ``_introduce`` re-asks the pending question, so
            # answering mid-call costs the booking nothing.
            intro = detect_self_introduction_request(trimmed)
            if intro is not None and classify_intent(trimmed).intent is Intent.UNKNOWN:
                await self._introduce(intro)
                return True

            # Scope guard. The mentor's boundary is only ride-booking and
            # fare-quote; anything else is refused with a fixed message. The
            # extraction model cannot free-form answer such a question anyway —
            # this replaces re-asking and then spending a human on chit-chat,
            # and it must run before the extractor so "thời tiết ở Hồ Gươm" is
            # not read as a booking (``src.core.engine.guardrails.scope``). Consulted only
            # when the utterance has no booking/fare/status keyword, so a real
            # booking mention always wins.
            if (
                self._config.scope_guard_enabled
                and self._snapshot.intent is Intent.UNKNOWN
                and classify_intent(trimmed).intent is Intent.UNKNOWN
                and is_out_of_scope(trimmed)
            ):
                await self._say(prompts.SCOPE_REFUSAL)
                return True

            vehicles = (await self._tools.list_vehicles()).vehicles
            reading = await self._extractor.extract(trimmed, self._snapshot, vehicles)

            # The fare offer is the final confirmation question. A voice-only
            # customer must be able to accept it without pressing a button.
            if self._snapshot.status is CallStatus.READY_TO_BOOK and reading.affirmation is True:
                await self._confirm_booking()
                return True

            # A spoken answer to the question just asked. Without this a
            # voice-only customer can never get past the read-back: saying
            # "đúng rồi" would be treated as a new address.
            if await self._answer_confirmation(reading):
                return True

            # Answer the question that was actually asked, before mining the
            # turn for anything else.
            if await self._answer_vehicle_question(reading):
                return True

            # A different car named once one is already chosen — at any step
            # before the confirmation, including at the offer.
            if await self._change_vehicle(reading):
                return True

            if await self._answer_schedule_question(trimmed):
                return True

            # A pickup time named outside the question that asks for it: early,
            # while an address is still being read back, or at the offer.
            if await self._change_schedule(trimmed, reading):
                return True

            if not await self._ensure_intent(reading):
                return True

            if self._snapshot.intent is Intent.TRIP_STATUS:
                await self._say(prompts.TRIP_STATUS_UNSUPPORTED)
                await self._escalate(HandoffReason.UNSUPPORTED_REQUEST)
                return True

            await self._fill_slots(trimmed, reading)
            if self._handed_off:
                return True

            if reading.vehicle_id and not self._snapshot.vehicle_id:
                await self._update(vehicle_id=reading.vehicle_id)

            await self._prompt_next()
            return True

    async def _answer_confirmation(self, reading: Extraction) -> bool:
        """Applies a yes/no to the slot currently being read back.

        Returns True when the turn was consumed as an answer. A turn that says
        neither yes nor no falls through to normal handling — the customer may
        be correcting the address instead of answering.
        """
        awaiting = _AWAITING_SLOT.get(self._snapshot.status)
        if awaiting is None or reading.affirmation is None:
            return False

        # A correction carries its own address; treat it as a correction rather
        # than a bare "no", so the customer does not have to say it twice.
        if reading.affirmation is False and (reading.pickup_text or reading.destination_text):
            return False

        if reading.affirmation:
            await self._confirm_slot(awaiting)
        else:
            await self._reject_slot(awaiting)
        return True

    async def _answer_vehicle_question(self, reading: Extraction) -> bool:
        """Applies a vehicle choice when a vehicle choice is what was asked for.

        Returns True when the turn was consumed as that answer.

        Without this, "xe 4 chỗ" went on to `_fill_slots` like any other turn.
        An extractor that reads an address out of it — and one did — has its
        result written straight over the destination, because `_fill_slots`
        replaces the slot with a bare `AddressSlot(raw=...)`. The customer had
        explicitly confirmed that address; the machine asked them a question,
        got its answer, and threw away the answer to the previous one.

        Deliberately narrow: only when the machine is waiting for a vehicle and
        the turn names one. A turn naming both a vehicle and an address earlier
        in the call still fills slots as before.
        """
        if self._snapshot.vehicle_id is not None or not reading.vehicle_id:
            return False
        if next_action(self._snapshot).kind is not ActionKind.ASK_VEHICLE:
            return False
        await self._update(vehicle_id=reading.vehicle_id)
        await self._prompt_next()
        return True

    async def _ask_schedule(self) -> None:
        """Asks when the customer wants the car, varying the wording each time.

        Asking one sentence three times is what makes an agent sound like a
        recording, and it is also useless: a caller who did not parse "hẹn giờ
        đón" will not parse it repeated. After ``_MAX_SCHEDULE_ASKS`` the ride
        falls back to an immediate one, said out loud — the customer still has
        the booking confirmation to refuse, and a call cannot sit on this
        question forever.
        """
        asked = self._snapshot.schedule_attempts
        if asked >= _MAX_SCHEDULE_ASKS:
            await self._update(schedule=_immediately())
            await self._say(prompts.schedule_defaulted_to_now())
            await self._quote_and_offer()
            return

        await self._update(status=CallStatus.COLLECTING_SCHEDULE, schedule_attempts=asked + 1)
        if asked == 0:
            await self._say(prompts.ASK_SCHEDULE)
            return
        await self._say(prompts.schedule_not_understood(asked - 1))

    async def _answer_schedule_question(self, utterance: str) -> bool:
        """Reads a pickup time when a pickup time is what was asked for.

        Narrow for the same reason :meth:`_answer_vehicle_question` is: "8 giờ"
        must not reach ``_fill_slots``, where an extractor that reads an address
        out of it overwrites one the customer already confirmed.

        A turn naming no time at all is *not* consumed. At this point the
        customer may be correcting an address instead of answering, and
        swallowing that would cost them the correction; falling through re-asks
        the question anyway.
        """
        if self._snapshot.schedule is not None:
            return False
        if next_action(self._snapshot).kind is not ActionKind.ASK_SCHEDULE:
            return False

        schedule = parse_schedule(utterance, self._now_ms())
        if schedule is not None:
            await self._update(schedule=schedule)
            await self._prompt_next()
            return True

        # "Sáng mai" is a window, not a time. Asking for the hour is a better
        # question than "em chưa nghe rõ", and choosing 07:00 for them would be
        # the machine deciding something the customer never said.
        window = named_time_window(utterance)
        if window is None:
            return False

        await self._update(schedule_attempts=self._snapshot.schedule_attempts + 1)
        if self._snapshot.schedule_attempts > _MAX_SCHEDULE_ASKS:
            await self._update(schedule=_immediately())
            await self._say(prompts.schedule_defaulted_to_now())
            await self._quote_and_offer()
            return True
        await self._say(prompts.ask_schedule_hour(window))
        return True

    async def _change_vehicle(self, reading: Extraction) -> bool:
        """A different car, named after one was already chosen.

        Nothing is settled until the booking is confirmed, so the customer may
        change the car at any point up to it — including while the offer is on
        the table. The fare depends on the car, so that case is re-quoted rather
        than merely re-said.

        Narrow on purpose. Only a turn that names a car reaches here, and not
        while the machine is the one asking — :meth:`_answer_vehicle_question`
        owns that turn — nor before the intent is known, where answering the
        question actually asked still comes first. A turn naming a car *and* an
        address applies the car but is not consumed, so the address still
        reaches ``_fill_slots``.
        """
        chosen = reading.vehicle_id
        if not chosen or chosen == self._snapshot.vehicle_id:
            return False
        if self._snapshot.intent is Intent.UNKNOWN:
            return False
        if next_action(self._snapshot).kind is ActionKind.ASK_VEHICLE:
            return False

        await self._update(vehicle_id=chosen)
        if reading.pickup_text or reading.destination_text:
            return False
        if self._snapshot.status is CallStatus.READY_TO_BOOK:
            await self._quote_and_offer()
        else:
            await self._prompt_next()
        return True

    async def _change_schedule(self, utterance: str, reading: Extraction) -> bool:
        """A pickup time named at any point before the confirmation.

        Said early — while an address is still being read back — it used to be
        dropped, and the customer was asked for it again two questions later.

        A turn that also names an address is left alone entirely: a normalized
        address can carry something clock-shaped ("số 8H Trần Hưng Đạo" strips
        to "so 8h ..."), and reading an hour out of that would send a car at a
        time nobody said. Losing a time the machine is going to ask for anyway
        is the cheaper mistake.
        """
        if self._snapshot.intent is Intent.UNKNOWN:
            return False
        if next_action(self._snapshot).kind is ActionKind.ASK_SCHEDULE:
            # :meth:`_answer_schedule_question` owns the turn, and it also
            # handles "sáng mai", which is a window rather than a time.
            return False
        if reading.pickup_text or reading.destination_text:
            return False

        schedule = parse_schedule(utterance, self._now_ms())
        if schedule is None or schedule == self._snapshot.schedule:
            return False
        await self._update(schedule=schedule)
        if self._snapshot.status is CallStatus.READY_TO_BOOK:
            # The fare does not depend on the hour, so the offer is simply made
            # again rather than re-priced.
            await self._quote_and_offer()
        else:
            await self._prompt_next()
        return True

    async def _ensure_intent(self, reading: Extraction) -> bool:
        """Returns False when the turn was escalated instead of classified."""
        if self._snapshot.intent is not Intent.UNKNOWN:
            return True

        if (
            reading.intent is Intent.UNKNOWN or reading.intent_confidence < self._config.intent_confidence_threshold
        ) and not (reading.pickup_text or reading.destination_text):
            # Ask again before giving up. Every other uncertainty in this
            # machine gets a second chance — a low recognition score has
            # `max_recognition_failures`, an ambiguous address has
            # `max_address_clarifications` — and an unclear intent had none. A
            # customer opening with "xin chào" was handed to an operator before
            # ViOla had asked them anything.
            attempts = self._snapshot.intent_attempts + 1
            await self._update(intent_confidence=reading.intent_confidence, intent_attempts=attempts)
            if attempts > self._config.max_recognition_failures:
                await self._escalate(HandoffReason.LOW_INTENT_CONFIDENCE)
                return False
            await self._say(prompts.ask_intent(attempts - 1))
            return False

        resolved = Intent.BOOK_RIDE if reading.intent is Intent.UNKNOWN else reading.intent
        await self._update(intent=resolved, intent_confidence=reading.intent_confidence)
        return True

    def _pending_lookups(self, utterance: str, reading: Extraction) -> list[tuple[SlotKind, str]]:
        """Which addresses this turn asks us to look up, in the order they apply."""
        wanted: list[tuple[SlotKind, str]] = []
        if reading.pickup_text:
            wanted.append((SlotKind.PICKUP, reading.pickup_text))
        elif (
            not self._snapshot.pickup.raw
            and self._snapshot.status is CallStatus.COLLECTING_PICKUP
            and (whole := address_or_none(utterance))
        ):
            # Only when the turn names somewhere. Sending the whole utterance
            # unchecked meant "Ờ, tôi muốn đi từ." went to the geocoder, which
            # answers a preposition with whatever it can find.
            wanted.append((SlotKind.PICKUP, whole))

        if reading.destination_text:
            wanted.append((SlotKind.DESTINATION, reading.destination_text))
        elif (
            not self._snapshot.destination.raw
            and self._snapshot.status is CallStatus.COLLECTING_DESTINATION
            and (whole := address_or_none(utterance))
        ):
            wanted.append((SlotKind.DESTINATION, whole))
        return wanted

    async def _fill_slots(self, utterance: str, reading: Extraction) -> None:
        """Resolve whatever addresses this turn named.

        Both lookups leave together. They used to run one after the other, and
        a measured call spent 6566 ms in the pair — the geocoder answers in
        about three seconds and we were paying for it twice in series. Applying
        the answers stays sequential and in order, because that is what touches
        the snapshot and the transcript.
        """
        wanted = self._pending_lookups(utterance, reading)
        if not wanted:
            return

        # Published before the lookups so the screen shows what was heard while
        # the geocoder is still working.
        for slot, raw in wanted:
            await self._set_slot(slot, AddressSlot(raw=raw))

        outcomes = await self._say_if_slow(asyncio.gather(*(self._lookup(raw) for _, raw in wanted)))

        for (slot, raw), outcome in zip(wanted, outcomes, strict=True):
            await self._apply_lookup(slot, raw, outcome)
            # A failed pickup hands the call over; the destination that came
            # with it is no longer ours to answer.
            if self._handed_off:
                return

    # ── explicit customer decisions ─────────────────────────────────────────

    async def choose_candidate(self, slot: SlotKind, candidate_id: str) -> bool:
        async with self._lock:
            if not self._accepting_commands:
                return False
            current = self._slot(slot)
            selected = next((c for c in current.candidates if c.id == candidate_id), None)
            if selected is None:
                # The candidate list moved on; re-asking beats booking the wrong place.
                return False
            await self._set_slot(slot, current.model_copy(update={"selected": selected, "confirmed": False}))
            await self._append(TranscriptRole.CUSTOMER, prompts.chose_candidate(selected.display_address))
            await self._prompt_next()
            return True

    async def confirm_slot(self, slot: SlotKind) -> bool:
        """The only place ``confirmed`` becomes true."""
        async with self._lock:
            if not self._accepting_commands:
                return False
            return await self._confirm_slot(slot)

    async def _confirm_slot(self, slot: SlotKind, *, echo: bool = True) -> bool:
        current = self._slot(slot)
        if current.selected is None:
            # Nothing has been read back yet, so there is nothing the customer
            # could have agreed to.
            return False
        await self._set_slot(slot, current.model_copy(update={"confirmed": True}))
        if echo:
            await self._append(TranscriptRole.CUSTOMER, prompts.CONFIRMED_SHORT)
        await self._prompt_next()
        return True

    async def reject_slot(self, slot: SlotKind) -> bool:
        """Rejection clears the selection and the confirmation, then re-asks."""
        async with self._lock:
            if not self._accepting_commands:
                return False
            return await self._reject_slot(slot)

    async def _reject_slot(self, slot: SlotKind, *, echo: bool = True) -> bool:
        cleared = reject_slot(self._slot(slot))
        await self._set_slot(slot, cleared.model_copy(update={"raw": None, "candidates": []}))
        if echo:
            await self._append(TranscriptRole.CUSTOMER, prompts.REJECTED_SHORT)
        await self._prompt_next()
        return True

    async def choose_vehicle(self, vehicle_id: str) -> bool:
        async with self._lock:
            if not self._accepting_commands:
                return False
            vehicles = (await self._tools.list_vehicles()).vehicles
            chosen = next((v for v in vehicles if v.id == vehicle_id), None)
            if chosen is None:
                # An id that is not in the catalogue is a client bug, not a
                # customer choice. The ack reports it as unapplied so the UI can
                # re-ask instead of waiting for a turn that will never come.
                return False
            await self._update(vehicle_id=vehicle_id)
            await self._append(TranscriptRole.CUSTOMER, prompts.chose_vehicle(chosen.label))
            await self._prompt_next()
            return True

    async def choose_schedule(self, kind: ScheduleKind, text: str | None = None) -> bool:
        """Applies "đặt ngay" or "hẹn giờ" from the call screen.

        The client sends what the customer picked and, for a scheduled ride, the
        text they typed — never an instant. Resolving "20:30" against a clock is
        a derived value, and the rule that keeps a normalized address on the
        server keeps the pickup instant here too.
        """
        async with self._lock:
            if not self._accepting_commands:
                return False
            if kind is ScheduleKind.NOW:
                schedule = _immediately()
            else:
                parsed = parse_schedule(text or "", self._now_ms())
                if parsed is None or parsed.kind is not ScheduleKind.LATER:
                    # Unreadable, or a time already past. Reported as unapplied
                    # so the UI can say so, rather than booking an hour nobody
                    # meant.
                    return False
                schedule = parsed
            await self._update(schedule=schedule)
            await self._append(TranscriptRole.CUSTOMER, prompts.chose_schedule(schedule.display))
            await self._prompt_next()
            return True

    # ── booking ─────────────────────────────────────────────────────────────

    async def record_operator_booking(self, booking: Booking) -> bool:
        """The operator booked this call from the takeover screen.

        The customer is still on the line — the MVP bridges no audio to the
        operator, so from the caller's side nothing has visibly happened since
        "vui lòng giữ máy". This publishes the ride the same way an agent
        booking does, so the customer's screen shows the confirmation and the
        trip exactly as it would have, and the transcript records who booked it.

        The addresses come from the booking, not from the snapshot: the agent
        handed off *because* it could not resolve one of them, so the snapshot
        holds the ambiguous version and the operator's ticket holds the real
        one. Same for the car and the fare.

        Returns False when there is nothing to publish — no handoff in flight,
        or a ride already recorded — so a repeated queue event is harmless.
        """
        async with self._lock:
            if self._snapshot.status is CallStatus.COMPLETED:
                return False
            if not self._handed_off:
                # A ride the agent itself created goes through
                # ``_confirm_booking``; this path is only for the operator's.
                return False
            await self._update(
                status=CallStatus.COMPLETED,
                trip_reference=booking.id,
                pickup=AddressSlot(candidates=[booking.pickup], selected=booking.pickup, confirmed=True),
                destination=AddressSlot(
                    candidates=[booking.destination],
                    selected=booking.destination,
                    confirmed=True,
                ),
                vehicle_id=booking.fare.vehicle_id,
                fare=booking.fare,
                schedule=booking.schedule,
            )
            await self._append(TranscriptRole.SYSTEM, prompts.booking_created(booking.id))
            await self._say(prompts.handoff_booked(booking.schedule))
            await self._sink.booked(booking)
            return True

    async def confirm_booking(self) -> bool:
        async with self._lock:
            return await self._confirm_booking()

    async def _confirm_booking(self) -> bool:
        """Creates a booking while the caller already owns ``self._lock``."""
        if not self._accepting_commands:
            return False
        snapshot = self._snapshot
        if booking_blockers(snapshot.pickup, snapshot.destination) or not snapshot.vehicle_id:
            # The tool would refuse anyway; refusing here keeps the customer
            # from hearing "đang xử lý" for something that cannot happen.
            return False

        if next_action(snapshot).kind is ActionKind.ASK_SCHEDULE:
            # The customer said "sáng mai" and then pressed the booking button.
            # Taking it would send a car now for a ride they asked to schedule,
            # so the command is refused and the question asked again. A fare
            # question that ends in a booking never lands here: it is never
            # asked for a pickup time in the first place.
            await self._prompt_next()
            return False

        await self._update(status=CallStatus.EXECUTING_TOOL, last_error=None)
        try:
            result = await self._tools.create_booking(
                CreateBookingInput(
                    call_id=snapshot.call_id,
                    customer_phone_masked=snapshot.customer_phone_masked,
                    pickup=snapshot.pickup,
                    destination=snapshot.destination,
                    vehicle_id=snapshot.vehicle_id,
                    schedule=snapshot.schedule,
                ),
                actor=self._actor,
            )
        except ViolaError as error:
            await self._update(status=CallStatus.READY_TO_BOOK, last_error=error.message)
            await self._say(prompts.BOOKING_BUSY)
            return True

        booking = result.booking
        await self._update(status=CallStatus.COMPLETED, trip_reference=booking.id)
        await self._append(TranscriptRole.SYSTEM, prompts.booking_created(booking.id))
        await self._say(prompts.booking_done(booking.schedule))
        await self._sink.booked(booking)
        return True
