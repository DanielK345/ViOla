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

from src.core.engine.conversation.contracts import (
    ConversationConfig,
    ConversationSink,
    ConversationTools,
)
from src.core.engine.conversation.parts.booking_flow import BookingMixin
from src.core.engine.conversation.parts.closing import ClosingMixin
from src.core.engine.conversation.parts.prompting import PromptingMixin
from src.core.engine.conversation.parts.questions import QuestionsMixin
from src.core.engine.conversation.parts.schedule_flow import ScheduleMixin
from src.core.engine.conversation.parts.slots import SlotsMixin
from src.core.engine.conversation.parts.vehicle_flow import VehicleMixin
from src.core.engine.domain import (
    AddressSlot,
    AuthUser,
    CallSnapshot,
    CallStatus,
    EndRequest,
    HandoffReason,
    Intent,
    SlotKind,
    TranscriptEntry,
    TranscriptRole,
    redact_text,
)
from src.core.engine.guardrails import InjectionScanner, is_out_of_scope
from src.core.nlu.barge_in import is_barge_in_only
from src.core.nlu.closing import detect_cancel_ride_request, detect_end_call_request, detect_repeat_request
from src.core.nlu.confirmation import (
    asks_to_return_to_assistant,
    has_additional_driver_request,
    is_plain_acceptance,
)
from src.core.nlu.intent import classify_intent, detect_handoff_request, detect_self_introduction_request

from . import prompts
from .extraction import Extractor, KeywordExtractor

logger = logging.getLogger("alosm.engine")


class ConversationMachine(
    ClosingMixin,
    PromptingMixin,
    SlotsMixin,
    VehicleMixin,
    QuestionsMixin,
    ScheduleMixin,
    BookingMixin,
):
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
        # Takes a customer back out of the operator queue. Returns False when
        # that is no longer possible (an operator has the call). Absent where
        # there is no queue to leave, in which case coming back is refused.
        cancel_handoff: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        self._cancel_handoff = cancel_handoff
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

    # ── ending the call ─────────────────────────────────────────────────────

    # ── prompting ───────────────────────────────────────────────────────────

    # ── slot resolution ─────────────────────────────────────────────────────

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
                    # The one thing a customer can still do on their own is
                    # leave the queue, and only while nobody has picked up.
                    if (
                        self._snapshot.status is CallStatus.HANDOFF_PENDING
                        and asks_to_return_to_assistant(trimmed)
                    ):
                        await self._append(TranscriptRole.CUSTOMER, trimmed, confidence=confidence)
                        return await self._resume_from_handoff()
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
                        extra={"alosm_fields": {"reason": scan.reason}},
                    )
                    await self._escalate(HandoffReason.SUSPECTED_INJECTION)
                    return True

            if confidence is not None and confidence < self._config.stt_confidence_threshold:
                # An answer to the offer that was itself heard badly is asked
                # again, not counted: it would otherwise trigger a second offer
                # for the failure the first one was already about.
                if self._snapshot.handoff_offer is not None:
                    await self._say(prompts.HANDOFF_OFFER_REASK)
                    return True
                failures = self._snapshot.recognition_failures + 1
                await self._update(recognition_failures=failures)
                if self._failures_reached(failures):
                    await self._offer_handoff(HandoffReason.REPEATED_RECOGNITION_FAILURE)
                    return True
                await self._say(prompts.not_understood(failures - 1))
                return True

            # The count is of *consecutive* misses: a turn the recogniser heard
            # well ends the streak.
            if self._snapshot.recognition_failures:
                await self._update(recognition_failures=0)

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

            # "Khoan đã" and nothing else: the customer stopped the agent and is
            # about to speak. Answering with the last question again would talk
            # over them; one short acknowledgement, no recognition failure.
            if is_barge_in_only(trimmed):
                await self._say(prompts.BARGE_IN_LISTENING)
                return True

            # An operator was suggested and this turn answers that.
            if await self._resolve_handoff_offer(trimmed):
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

            # "Giá bao nhiêu", "bao lâu xe tới", "có xe 7 chỗ không": answered
            # and asked past. First of all, because everything below would take
            # the question for an answer: the vehicle in it chosen, the "có" in
            # it taken for a yes to the read-back or to the fare offer, the
            # "những" in "có những loại xe nào" for "…nhưng đón tôi cách đó".
            if await self._answer_question(trimmed, reading, vehicles):
                return True

            # The fare offer is the final confirmation question. A voice-only
            # customer must be able to accept it without pressing a button.
            if self._snapshot.status is CallStatus.READY_TO_BOOK:
                # "Xác nhận, nhưng đón tôi cách đó 2 km" is not a clean yes to the quote.
                if reading.affirmation is True and has_additional_driver_request(trimmed):
                    await self._say(prompts.CONFIRM_HAS_EXTRA_REQUEST)
                    return True
                # Only a turn that is nothing but a yes books. A yes-word inside
                # a longer sentence is not one: "ừ để tôi hỏi chồng" and "đồ vô
                # dụng" both used to book a real ride. Anything else falls
                # through and is answered — the quote is read again, or the
                # change it asks for is made. "chốt" and "đặt luôn" are not in
                # the keyword list, so the keyword reading may be None for them.
                if reading.affirmation is not False and is_plain_acceptance(trimmed):
                    await self._confirm_booking()
                    return True

            # A spoken answer to the question just asked. Without this a
            # voice-only customer can never get past the read-back: saying
            # "đúng rồi" would be treated as a new address.
            if await self._answer_confirmation(reading):
                return True

            # "Tòa B", "cái thứ hai": a spoken pick among the addresses just
            # read out. Without it only the on-screen buttons could answer.
            if await self._answer_disambiguation(trimmed, reading):
                return True

            # A car the menu does not carry is answered, not ignored: the old
            # behaviour re-asked the same question and left the customer to
            # guess that the car they named was refused.
            if await self._reject_unsupported_vehicle(trimmed, reading, vehicles):
                return True

            # "Đổi điểm đón" with no place named: ask for it.
            if await self._ask_replacement(trimmed, reading, vehicles):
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

            spoke = await self._fill_slots(trimmed, reading)
            if self._handed_off or spoke:
                return True

            if reading.vehicle_id and not self._snapshot.vehicle_id:
                await self._update(vehicle_id=reading.vehicle_id)

            await self._prompt_next()
            return True

    # ── explicit customer decisions ─────────────────────────────────────────

    # ── booking ─────────────────────────────────────────────────────────────
