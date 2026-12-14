"""The conversation state machine, driven end to end with fake tools.

These are the four scenarios the demo has to survive
(``docs/claude-mvp-demo-guide.md`` §12): success, ambiguous address, address
correction, and HITL — plus the negative paths that must not be reachable.
"""

from __future__ import annotations

import time
from dataclasses import replace

import pytest

from src.core.engine.conversation import ConversationConfig, ConversationMachine
from src.core.engine.conversation.prompts import (
    ADDRESS_LOOKUP_DOWN,
    ASK_VEHICLE,
    FARE_LOOKUP_DOWN,
    GREETING,
    HANDOFF_HOLD,
    HANDOFF_NO_OPERATOR,
    RECOGNITION_DOWN,
    SCOPE_REFUSAL,
    SELF_INTRO_CAPABILITY,
    SELF_INTRO_IDENTITY,
    ask_intent,
)
from src.core.engine.domain import (
    AuthUser,
    Booking,
    CallSnapshot,
    CallStatus,
    EndRequest,
    EngineError,
    ErrorCode,
    HandoffReason,
    Intent,
    QueueEntry,
    ScheduleKind,
    SlotKind,
    TranscriptEntry,
    TranscriptRole,
    UserRole,
)
from tests.test_core.engine.support import FakeHub as HitlHub
from tests.test_core.engine.support import FakeQueue as QueueStore
from tests.test_core.engine.support import FakeTools as ToolRegistry
from tests.test_core.engine.support import build_providers


class RecordingSink:
    """Captures what the customer would see and hear."""

    def __init__(self) -> None:
        self.states: list[CallSnapshot] = []
        self.transcript: list[TranscriptEntry] = []
        self.said: list[str] = []
        #: Chỉ những câu chen vào để lấp im lặng, không phải câu trả lời.
        self.fillers: list[str] = []
        self.bookings: list[Booking] = []
        self.handoffs: list[QueueEntry] = []

    async def state_changed(self, snapshot: CallSnapshot) -> None:
        self.states.append(snapshot)

    async def transcript_appended(self, entry: TranscriptEntry) -> None:
        self.transcript.append(entry)

    async def speak(self, text: str, *, filler: bool = False) -> None:
        self.said.append(text)
        if filler:
            self.fillers.append(text)

    async def booked(self, booking: Booking) -> None:
        self.bookings.append(booking)

    async def handed_off(self, entry: QueueEntry) -> None:
        self.handoffs.append(entry)

    @property
    def last_state(self) -> CallSnapshot:
        return self.states[-1]

    def said_matching(self, needle: str) -> bool:
        return any(needle in line for line in self.said)


#: 2026-08-22 14:30 +07:00. The pickup time is the one thing the machine reads
#: from a wall clock, so the tests pin it — "8 giờ" has to mean the same instant
#: whether the suite runs at noon or at midnight.
FIXED_NOW_MS = 1_787_383_800_000


CUSTOMER = AuthUser(id="cust-4567", role=UserRole.CUSTOMER, display_name="0901***567", phone="0901***567")


def build(config: ConversationConfig | None = None) -> tuple[ConversationMachine, RecordingSink]:
    providers = build_providers()
    tools = ToolRegistry(providers, QueueStore())
    sink = RecordingSink()
    machine = ConversationMachine(
        call_id="CA-20260808-TEST",
        actor=CUSTOMER,
        tools=tools,
        sink=sink,
        config=config or ConversationConfig(),
        started_at=1_770_000_000_000,
        now_ms=lambda: FIXED_NOW_MS,
    )
    return machine, sink


async def started() -> tuple[ConversationMachine, RecordingSink]:
    machine, sink = build()
    await machine.start()
    return machine, sink


class TestGreeting:
    async def test_the_call_greets_and_then_waits_for_the_customer(self) -> None:
        _, sink = await started()
        assert sink.said[0].startswith("AloSM xin nghe")
        assert sink.last_state.status is CallStatus.COLLECTING_INTENT

    async def test_starting_twice_does_not_greet_twice(self) -> None:
        machine, sink = await started()
        await machine.start()
        assert len(sink.said) == 1


class TestHappyPath:
    async def test_spoken_final_confirmation_creates_the_booking(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.submit_utterance("xác nhận")
        await machine.submit_utterance("xác nhận")
        await machine.submit_utterance("xe 4 chỗ")
        await machine.submit_utterance("đi luôn")
        assert machine.snapshot.status is CallStatus.READY_TO_BOOK

        await machine.submit_utterance("Xác nhận.")

        assert machine.snapshot.status is CallStatus.COMPLETED
        assert len(sink.bookings) == 1
        assert machine.snapshot.trip_reference is not None

    @pytest.mark.parametrize("answer", ["xác nhận", "xác nhận đúng"])
    async def test_spoken_confirmation_advances_past_pickup(self, answer: str) -> None:
        machine, _ = await started()

        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP

        await machine.submit_utterance(answer)

        assert machine.snapshot.pickup.confirmed is True
        assert machine.snapshot.status is CallStatus.CONFIRMING_DESTINATION

    async def test_a_full_booking_from_one_utterance_plus_confirmations(self) -> None:
        machine, sink = await started()

        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        assert machine.snapshot.intent is Intent.BOOK_RIDE
        assert machine.snapshot.pickup.selected is not None, "one candidate is selected"
        assert machine.snapshot.pickup.confirmed is False, "but never auto-confirmed"
        assert sink.said_matching("Điểm đón là Hồ Hoàn Kiếm")

        await machine.confirm_slot(SlotKind.PICKUP)
        assert sink.said_matching("Điểm đến là Times City")

        await machine.confirm_slot(SlotKind.DESTINATION)
        assert sink.said_matching("4 chỗ hay 7 chỗ")

        await machine.choose_vehicle("sedan4")
        assert sink.said_matching("bây giờ hay hẹn giờ")
        await machine.choose_schedule(ScheduleKind.NOW)
        assert machine.snapshot.fare is not None
        assert sink.said_matching("Cước tạm tính")

        await machine.confirm_booking()
        assert machine.snapshot.status is CallStatus.COMPLETED
        assert len(sink.bookings) == 1
        assert sink.said_matching("Đặt xe thành công")

    async def test_a_repeated_confirm_booking_does_not_create_a_second_ride(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        await machine.choose_vehicle("sedan4")
        await machine.choose_schedule(ScheduleKind.NOW)

        await machine.confirm_booking()
        await machine.confirm_booking()

        assert len(sink.bookings) == 1


class TestAmbiguousAddress:
    async def test_candidates_are_offered_and_nothing_is_selected(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Keangnam đến Times City")

        pickup = machine.snapshot.pickup
        assert len(pickup.candidates) == 2
        assert pickup.selected is None, "an ambiguous address must not be resolved for the customer"
        assert sink.said_matching("Em tìm thấy vài địa chỉ gần giống")

    async def test_choosing_a_candidate_still_requires_confirmation(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Keangnam đến Times City")

        await machine.choose_candidate(SlotKind.PICKUP, "geo-keangnam-b")
        assert machine.snapshot.pickup.selected is not None
        assert machine.snapshot.pickup.selected.id == "geo-keangnam-b"
        assert machine.snapshot.pickup.confirmed is False
        assert sink.said_matching("Tòa B")

    async def test_an_unknown_candidate_id_is_ignored(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Keangnam đến Times City")
        await machine.choose_candidate(SlotKind.PICKUP, "geo-somewhere-else")
        assert machine.snapshot.pickup.selected is None

    async def test_an_address_with_no_match_asks_again_instead_of_guessing(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ chỗ hôm trước đến Times City")
        assert sink.said_matching("chưa tìm được địa chỉ")
        assert machine.snapshot.pickup.selected is None


class TestCorrection:
    async def test_spoken_change_pickup_clears_it_and_asks_for_a_new_one(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")

        await machine.submit_utterance("đổi điểm đón")

        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP
        assert machine.snapshot.pickup.selected is None
        assert machine.snapshot.pickup.confirmed is False

    async def test_spoken_change_pickup_with_address_replaces_it_immediately(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")

        await machine.submit_utterance("đổi điểm đón sang Ga Hà Nội")

        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP
        assert machine.snapshot.pickup.selected is not None
        assert machine.snapshot.pickup.selected.id == "geo-gahanoi"
        assert machine.snapshot.pickup.confirmed is False

    async def test_spoken_change_destination_clears_it_and_asks_for_a_new_one(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.submit_utterance("xác nhận")
        assert machine.snapshot.status is CallStatus.CONFIRMING_DESTINATION

        await machine.submit_utterance("đổi điểm đến")

        assert machine.snapshot.status is CallStatus.COLLECTING_DESTINATION
        assert machine.snapshot.destination.selected is None
        assert machine.snapshot.destination.confirmed is False

    async def test_spoken_change_destination_with_address_replaces_it_immediately(
        self,
    ) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.submit_utterance("xác nhận")
        assert machine.snapshot.status is CallStatus.CONFIRMING_DESTINATION

        await machine.submit_utterance("đổi điểm đến sang Ga Hà Nội")

        assert machine.snapshot.status is CallStatus.CONFIRMING_DESTINATION
        assert machine.snapshot.destination.selected is not None
        assert machine.snapshot.destination.selected.id == "geo-gahanoi"
        assert machine.snapshot.destination.confirmed is False

    async def test_contextual_change_replaces_the_destination_being_confirmed(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.submit_utterance("xác nhận")
        assert machine.snapshot.status is CallStatus.CONFIRMING_DESTINATION

        await machine.submit_utterance("Đổi thành Ga Hà Nội,")

        assert machine.snapshot.status is CallStatus.CONFIRMING_DESTINATION
        assert machine.snapshot.destination.selected is not None
        assert machine.snapshot.destination.selected.id == "geo-gahanoi"
        assert machine.snapshot.destination.confirmed is False

    async def test_rejecting_a_slot_clears_the_selection_and_re_asks(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        assert machine.snapshot.pickup.confirmed is True

        await machine.reject_slot(SlotKind.PICKUP)

        pickup = machine.snapshot.pickup
        assert pickup.confirmed is False
        assert pickup.selected is None
        assert pickup.raw is None
        assert pickup.candidates == []
        assert sink.said_matching("điểm đón ở đâu")

    async def test_a_corrected_address_can_be_re_filled_and_confirmed(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.reject_slot(SlotKind.PICKUP)

        await machine.submit_utterance("Ga Hà Nội")
        await machine.confirm_slot(SlotKind.PICKUP)

        assert machine.snapshot.pickup.confirmed is True
        assert machine.snapshot.pickup.selected is not None
        assert machine.snapshot.pickup.selected.id == "geo-gahanoi"


class TestLateCorrections:
    """Paths the browser version had but nothing pinned."""

    async def test_a_new_address_clears_an_earlier_confirmation(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        assert machine.snapshot.pickup.confirmed is True

        await machine.submit_utterance("Đặt xe từ Ga Hà Nội đến Times City")

        pickup = machine.snapshot.pickup
        assert pickup.selected is not None
        assert pickup.selected.id == "geo-gahanoi"
        assert pickup.confirmed is False, "a corrected address must be re-confirmed, not inherit the old yes"

    async def test_an_unrelated_answer_to_a_confirmation_re_asks(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP
        turns = len(sink.said)

        # Neither yes nor no, and no address either. Reading it as agreement
        # would confirm an address the customer never accepted.
        await machine.submit_utterance("hôm nay trời đẹp nhỉ")

        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP
        assert machine.snapshot.pickup.confirmed is False
        assert len(sink.said) > turns, "the agent must ask again rather than stall"

    async def test_a_mis_heard_yes_confirms_instead_of_looping(self) -> None:
        """«đúng không» ở vị trí trả lời là đồng ý, không phải từ chối.

        Máy nhận dạng nghe «đúng rồi» ra «đúng không» đủ thường xuyên để thành
        một vòng lặp: câu xác nhận bị đọc thành «không», máy hỏi lại đúng câu
        vừa hỏi, khách trả lời lại, và cứ thế. Người dùng gặp đúng vòng này ở
        bước đọc lại địa chỉ.
        """
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP
        asked = sink.said[-1]

        await machine.submit_utterance("đúng không ạ")

        assert machine.snapshot.pickup.confirmed is True
        assert sink.said[-1] != asked, "không được hỏi lại chính câu vừa hỏi"

    async def test_a_polite_refusal_still_refuses(self) -> None:
        """Ngoại lệ trên hẹp tới mức «không ạ» vẫn là từ chối."""
        machine, _sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP

        await machine.submit_utterance("không ạ")

        assert machine.snapshot.pickup.confirmed is False


class TestFareIntent:
    async def test_a_fare_question_quotes_and_then_offers_to_book(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Từ Hồ Gươm đến Times City hết bao nhiêu tiền")
        assert machine.snapshot.intent is Intent.FARE_ESTIMATE

        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        await machine.choose_vehicle("sedan4")
        assert sink.said_matching("Giá cước tạm tính")
        assert sink.said_matching("muốn đặt xe luôn không")

    async def test_the_customer_may_then_book(self) -> None:
        """US-05 separates the intents; it does not forbid booking afterwards."""
        machine, sink = await started()
        await machine.submit_utterance("Từ Hồ Gươm đến Times City hết bao nhiêu tiền")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        await machine.choose_vehicle("sedan4")

        assert await machine.confirm_booking() is True
        assert len(sink.bookings) == 1


class TestBookingGuard:
    async def test_confirm_booking_does_nothing_while_a_slot_is_unconfirmed(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        # Destination deliberately left unconfirmed.
        await machine.choose_vehicle("sedan4")

        await machine.confirm_booking()

        assert sink.bookings == []
        assert machine.snapshot.status is not CallStatus.COMPLETED

    async def test_confirm_booking_does_nothing_without_a_vehicle(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)

        await machine.confirm_booking()

        assert sink.bookings == []

    async def test_confirming_an_unselected_slot_is_a_no_op(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Keangnam đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        assert machine.snapshot.pickup.confirmed is False, "an ambiguous slot has nothing to confirm"


class TestEscalation:
    @pytest.mark.parametrize(
        "utterance",
        [
            "gặp tổng đài viên",
            "chuyển tổng đài viên",
            "cho tôi gặp nhân viên",
            "/transfer",
            "/agent",
        ],
    )
    async def test_spoken_operator_request_creates_a_handoff(self, utterance: str) -> None:
        machine, sink = await started()

        await machine.submit_utterance(utterance)

        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
        assert machine.snapshot.handoff_reason is HandoffReason.CUSTOMER_REQUESTED
        assert len(sink.handoffs) == 1
        assert sink.said_matching("đang kết nối với tổng đài viên")

    async def test_the_button_is_answered_the_same_way_as_the_words(self) -> None:
        """«Gặp tổng đài» on the call screen is the same request, spoken or not."""
        machine, sink = await started()

        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)

        assert sink.said_matching("đang kết nối với tổng đài viên")

    async def test_the_answer_comes_before_the_queue_is_written(self) -> None:
        """A caller who asks for a person and hears nothing assumes the line died.

        The queue write is the slow part — two inserts against PostgreSQL — so
        the acknowledgement cannot wait behind it. Pinned by ordering rather
        than by timing: the spoken line has to be on the wire before the entry
        reaches the sink.
        """
        machine, sink = await started()
        order: list[str] = []
        said, handed = sink.speak, sink.handed_off

        async def note_said(text: str, *, filler: bool = False) -> None:
            if "kết nối với tổng đài viên" in text:
                order.append("said")
            await said(text, filler=filler)

        async def note_handed(entry) -> None:
            order.append("queued")
            await handed(entry)

        sink.speak = note_said  # type: ignore[method-assign]
        sink.handed_off = note_handed  # type: ignore[method-assign]

        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)

        assert order == ["said", "queued"]

    async def test_a_queue_that_refuses_corrects_what_was_promised(self) -> None:
        """Having said "đang kết nối", the agent owes the caller the failure."""
        machine, sink = build()
        await machine.start()

        async def refuse(_payload):
            raise EngineError(ErrorCode.UNAVAILABLE, "hàng đợi không phản hồi")

        machine._tools.request_handoff = refuse  # type: ignore[method-assign]

        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)

        assert sink.said_matching("đang kết nối với tổng đài viên")
        assert sink.said_matching("chưa nối được tổng đài viên")
        assert machine.snapshot.status is CallStatus.FAILED

    async def test_an_explicit_request_hands_off_with_full_context(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Keangnam đến Times City")

        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)

        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
        assert len(sink.handoffs) == 1
        payload = sink.handoffs[0].payload
        assert payload.reason is HandoffReason.CUSTOMER_REQUESTED
        assert payload.intent is Intent.BOOK_RIDE
        assert "còn mơ hồ" in payload.summary
        assert payload.transcript, "the operator needs what was already said"
        assert payload.transcript_cursor == len(payload.transcript)
        # The operator books against this. The masked phone on the ticket is
        # not unique and the raw digits are gone, so without it a takeover
        # cannot attribute the ride to the account that made the call.
        assert payload.customer_id == CUSTOMER.id

    async def test_escalating_twice_enqueues_once(self) -> None:
        machine, sink = await started()
        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)
        await machine.escalate(HandoffReason.TOOL_FAILURE)
        assert len(sink.handoffs) == 1

    async def test_further_utterances_are_ignored_after_a_handoff(self) -> None:
        machine, sink = await started()
        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)
        before = len(sink.transcript)

        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")

        assert len(sink.transcript) == before, "the operator owns the call now"

    async def test_no_customer_command_can_change_a_handed_off_call(self) -> None:
        """The operator reads the payload captured at handoff time.

        If the customer's client could keep confirming slots, choosing a
        vehicle or clearing an address, the live snapshot would drift away from
        what the operator was handed — and AloSM would keep talking on a call
        it no longer owns.
        """
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)
        frozen = machine.snapshot
        turns = len(sink.said)

        assert await machine.confirm_slot(SlotKind.PICKUP) is False
        assert await machine.choose_candidate(SlotKind.PICKUP, "geo-hoankiem") is False
        assert await machine.reject_slot(SlotKind.DESTINATION) is False
        assert await machine.choose_vehicle("sedan4") is False
        assert await machine.confirm_booking() is False

        assert machine.snapshot.pickup == frozen.pickup
        assert machine.snapshot.destination == frozen.destination
        assert machine.snapshot.vehicle_id is None
        assert len(sink.said) == turns, "the agent must fall silent after a handoff"
        assert sink.bookings == []

    async def test_no_customer_command_can_change_a_completed_call(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        await machine.choose_vehicle("sedan4")
        await machine.choose_schedule(ScheduleKind.NOW)
        await machine.confirm_booking()
        frozen = machine.snapshot

        assert await machine.reject_slot(SlotKind.PICKUP) is False
        assert await machine.choose_vehicle("suv7") is False
        assert await machine.submit_utterance("đổi sang Ga Hà Nội") is False

        assert machine.snapshot.pickup == frozen.pickup
        assert machine.snapshot.vehicle_id == "sedan4"
        assert len(sink.bookings) == 1

    async def test_a_greeting_is_answered_with_a_question_not_a_handoff(self) -> None:
        """Reported from a live call: "xin chào" reached an operator at once.

        AloSM had not asked the customer anything yet. Handing someone to a
        human before finding out what they want is not a fallback, it is a
        failure to start the conversation.
        """
        machine, sink = await started()
        await machine.submit_utterance("xin chào")

        assert machine.snapshot.handoff_reason is None
        assert sink.handoffs == []
        # And answered the way a person answers a greeting, not with a menu.
        assert sink.said_matching("AloSM nghe đây")

    async def test_unrelated_speech_suggests_an_operator_once_the_asking_runs_out(self) -> None:
        """The escape hatch stays, but as a question: the customer decides."""
        machine, sink = build(ConversationConfig(handoff_offer_after_failures=2))
        await machine.start()

        for _ in range(2):
            await machine.submit_utterance("Alo alo nghe rõ không")

        assert machine.snapshot.handoff_offer is HandoffReason.LOW_INTENT_CONFIDENCE
        assert machine.snapshot.handoff_reason is None
        assert sink.handoffs == []

        await machine.submit_utterance("có")

        assert machine.snapshot.handoff_reason is HandoffReason.LOW_INTENT_CONFIDENCE
        assert len(sink.handoffs) == 1

    async def test_a_trip_lookup_is_handed_off_as_unsupported(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Tôi muốn tra cứu chuyến")
        assert machine.snapshot.handoff_reason is HandoffReason.UNSUPPORTED_REQUEST
        assert sink.said_matching("tra cứu chuyến cần mã chuyến đi")

    async def test_repeated_low_confidence_suggests_an_operator_after_the_configured_limit(self) -> None:
        machine, sink = build(ConversationConfig(handoff_offer_after_failures=2))
        await machine.start()

        await machine.submit_utterance("gì đó", confidence=0.4)
        assert machine.snapshot.handoff_offer is None
        assert sink.said_matching("nghe chưa rõ")

        await machine.submit_utterance("gì đó nữa", confidence=0.4)
        assert machine.snapshot.handoff_offer is HandoffReason.REPEATED_RECOGNITION_FAILURE
        assert machine.snapshot.handoff_reason is None


class TestConfidenceHandling:
    async def test_a_missing_score_is_not_treated_as_a_low_score(self) -> None:
        """Typed input has no recognition confidence (ADR 0002)."""
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City", confidence=None)

        assert machine.snapshot.recognition_failures == 0
        assert not sink.said_matching("nghe chưa rõ")
        assert machine.snapshot.pickup.selected is not None

    async def test_a_score_below_the_threshold_asks_again(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City", confidence=0.5)

        assert machine.snapshot.recognition_failures == 1
        assert sink.said_matching("nghe chưa rõ")
        assert machine.snapshot.pickup.raw is None, "a turn we did not hear must not fill a slot"


class TestTranscript:
    async def test_a_phone_number_in_an_utterance_is_redacted_before_storage(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City, gọi tôi 0912345678")

        joined = " ".join(entry.text for entry in sink.transcript)
        assert "0912345678" not in joined
        assert "0912***678" in joined

    async def test_the_customer_turn_carries_its_confidence(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City", confidence=0.91)
        customer = [e for e in sink.transcript if e.role is TranscriptRole.CUSTOMER]
        assert customer[0].confidence == 0.91


class TestToolFailure:
    """A provider outage must escalate, not leave the customer on a dead line."""

    @staticmethod
    async def _unavailable(*_args, **_kwargs):
        raise EngineError(ErrorCode.UNAVAILABLE, "Dịch vụ không phản hồi.")

    async def test_a_geocoder_outage_escalates(self) -> None:
        machine, sink = await started()
        machine._tools.search_address = self._unavailable  # noqa: SLF001 - injected outage

        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")

        assert machine.snapshot.handoff_reason is HandoffReason.TOOL_FAILURE
        assert len(sink.handoffs) == 1

    async def test_a_fare_outage_escalates_after_both_slots_are_confirmed(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        machine._tools.quote_fare = self._unavailable  # noqa: SLF001 - injected outage

        await machine.choose_vehicle("sedan4")
        await machine.choose_schedule(ScheduleKind.NOW)

        assert machine.snapshot.handoff_reason is HandoffReason.TOOL_FAILURE

    async def test_a_booking_outage_keeps_the_call_recoverable(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        await machine.choose_vehicle("sedan4")
        await machine.choose_schedule(ScheduleKind.NOW)
        machine._tools.create_booking = self._unavailable  # noqa: SLF001 - injected outage

        await machine.confirm_booking()

        assert sink.bookings == []
        assert machine.snapshot.status is CallStatus.READY_TO_BOOK, (
            "the customer can retry; the confirmed slots survive"
        )
        assert machine.snapshot.pickup.confirmed is True
        assert sink.said_matching("hệ thống đặt xe đang bận")

    async def test_a_geocoder_outage_says_why_before_it_hands_over(self) -> None:
        """The transfer alone is not an explanation.

        A caller who has just read out an address and is passed to a human
        without a word assumes AloSM did not hear them, and starts the whole
        call over — the one outcome the handoff summary exists to prevent.
        """
        machine, sink = await started()
        machine._tools.search_address = self._unavailable  # noqa: SLF001 - injected outage

        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")

        assert sink.said.index(ADDRESS_LOOKUP_DOWN) < sink.said.index(HANDOFF_HOLD), "why, then who"

    async def test_a_fare_outage_says_why_before_it_hands_over(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        machine._tools.quote_fare = self._unavailable  # noqa: SLF001 - injected outage

        await machine.choose_vehicle("sedan4")
        await machine.choose_schedule(ScheduleKind.NOW)

        assert sink.said.index(FARE_LOOKUP_DOWN) < sink.said.index(HANDOFF_HOLD)

    @pytest.mark.parametrize("copy", [ADDRESS_LOOKUP_DOWN, FARE_LOOKUP_DOWN, RECOGNITION_DOWN])
    def test_no_outage_line_names_the_supplier(self, copy: str) -> None:
        """ "Goong đang lỗi" is nothing the customer can act on.

        It also puts a vendor's name into a sentence they may well repeat to
        the operator, and it stops being true the day the provider changes.
        The provider adapters do name themselves — those strings are for the
        log and the operator, and the machine replaces them before they are
        spoken.
        """
        lowered = copy.lower()
        assert "goong" not in lowered
        assert "gogoduk" not in lowered
        assert "api" not in lowered


class TestNobodyOnDuty:
    """What a caller is told when no operator has a console open.

    "Đang kết nối với tổng đài viên" would be a promise nobody is in a position
    to keep, and the caller would hold the line for a pickup that is not coming.
    The request is still queued — an operator who logs in a minute later sees
    it — so the honest version is that it was recorded, not that it failed.
    """

    @staticmethod
    def _with_hub(hub: HitlHub) -> tuple[ConversationMachine, RecordingSink]:
        providers = build_providers()
        sink = RecordingSink()
        machine = ConversationMachine(
            call_id="CA-20260808-TEST",
            actor=CUSTOMER,
            tools=ToolRegistry(providers, QueueStore(), hub),
            sink=sink,
            config=ConversationConfig(),
            started_at=1_770_000_000_000,
            now_ms=lambda: FIXED_NOW_MS,
        )
        return machine, sink

    async def test_an_empty_office_is_said_out_loud(self) -> None:
        machine, sink = self._with_hub(HitlHub())
        await machine.start()

        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)

        assert sink.said[-1] == HANDOFF_NO_OPERATOR
        assert HANDOFF_HOLD not in sink.said

    async def test_the_request_is_still_queued(self) -> None:
        # Being told nobody is there is not the same as being dropped. An
        # operator who logs in a minute later has to find this waiting.
        machine, sink = self._with_hub(HitlHub())
        await machine.start()

        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)

        assert len(sink.handoffs) == 1
        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING

    async def test_one_console_open_is_the_ordinary_promise(self) -> None:
        hub = HitlHub()
        hub.subscribe(operator_id="op-1")
        machine, sink = self._with_hub(hub)
        await machine.start()

        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)

        assert sink.said[-1] == HANDOFF_HOLD

    async def test_not_knowing_is_not_the_same_as_nobody(self) -> None:
        # A registry built without a hub answers `None`. Reading that as zero
        # would have AloSM telling every caller in every such setup that the
        # office is empty.
        machine, sink = await started()

        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)

        assert machine._tools.operators_available() is None  # noqa: SLF001
        assert sink.said[-1] == HANDOFF_HOLD

    def test_the_line_promises_nothing_the_machine_cannot_do(self) -> None:
        # There is no outbound call in this system, so "tôi sẽ gọi lại" would
        # be a promise nothing can act on — worse than the bad news itself.
        assert "gọi lại" not in HANDOFF_NO_OPERATOR


class TestEscalatingWithAReason:
    """``escalate(say=…)`` — for the failures the gateway sees, not the machine.

    Recognition dying is the one outage a customer cannot tell apart from being
    ignored: they are still talking and nothing is coming back. The gateway is
    what notices, so it needs a way to put a sentence in front of the transfer.
    """

    async def test_the_reason_is_said_before_the_handoff_acknowledgement(self) -> None:
        machine, sink = await started()

        await machine.escalate(HandoffReason.TOOL_FAILURE, say=RECOGNITION_DOWN)

        assert sink.said.index(RECOGNITION_DOWN) < sink.said.index(HANDOFF_HOLD)
        assert machine.snapshot.handoff_reason is HandoffReason.TOOL_FAILURE

    async def test_a_call_already_with_a_human_is_not_interrupted(self) -> None:
        # ``_escalate`` refuses a second handoff; the reason must not be
        # spoken over the operator either.
        machine, sink = await started()
        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)
        said_before = list(sink.said)

        await machine.escalate(HandoffReason.TOOL_FAILURE, say=RECOGNITION_DOWN)

        assert sink.said == said_before

    async def test_escalating_without_a_reason_is_unchanged(self) -> None:
        machine, sink = await started()

        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)

        assert sink.said[-1] == HANDOFF_HOLD


@pytest.mark.parametrize("slot", [SlotKind.PICKUP, SlotKind.DESTINATION])
async def test_both_slots_follow_the_same_confirmation_rules(slot: SlotKind) -> None:
    machine, _ = await started()
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    value = getattr(machine.snapshot, slot.value)
    assert value.selected is not None
    assert value.confirmed is False


class TestSlowLookups:
    """What the customer hears while an address is being looked up.

    A measured call spent 6566 ms inside two lookups and the caller heard
    nothing for all of it, against a PRD budget of 2.5 s end to end at p95.
    Two separate problems: the lookups ran one after the other, and nothing
    filled the wait.
    """

    def _slow_geocoder(self, seconds: float):
        providers = build_providers()
        providers.geocoder.search_delay_seconds = seconds
        return providers

    def _machine(self, seconds: float, config: ConversationConfig):
        providers = self._slow_geocoder(seconds)
        sink = RecordingSink()
        machine = ConversationMachine(
            call_id="CA-SLOW",
            actor=CUSTOMER,
            tools=ToolRegistry(providers, QueueStore()),
            sink=sink,
            config=config,
            started_at=1_770_000_000_000,
        )
        return machine, sink, providers

    async def test_two_addresses_are_looked_up_at_once(self) -> None:
        """One turn naming both should cost one lookup, not two in series."""
        delay = 0.2
        machine, _sink, _ = self._machine(delay, ConversationConfig(thinking_filler_seconds=10.0))
        await machine.start()

        began = time.monotonic()
        await machine.submit_utterance("từ Hồ Gươm đến Văn Miếu", confidence=0.95)
        elapsed = time.monotonic() - began

        assert machine.snapshot.pickup.raw is not None
        assert machine.snapshot.destination.raw is not None
        assert elapsed < delay * 1.8, f"the two lookups ran in series: {elapsed:.2f}s for a {delay:.2f}s geocoder"

    async def test_a_slow_lookup_is_acknowledged_rather_than_met_with_silence(
        self,
    ) -> None:
        machine, sink, _ = self._machine(0.2, ConversationConfig(thinking_filler_seconds=0.02))
        await machine.start()
        await machine.submit_utterance("từ Hồ Gươm đến Văn Miếu", confidence=0.95)

        assert sink.said_matching("chờ em một chút")

    async def test_the_acknowledgement_is_marked_as_a_filler(self) -> None:
        """Câu lấp im lặng phải tự khai nó không phải câu trả lời.

        Không có dấu này thì phép đo phía gateway bấm giờ tới nó và dừng — mà
        trên lượt có tra địa chỉ, đó là gần như mọi lượt đặt xe. Con số báo
        «2,2 giây» trong khi khách còn ngồi đợi thêm mấy giây nữa để nghe câu
        trả lời thật.
        """
        machine, sink, _ = self._machine(0.2, ConversationConfig(thinking_filler_seconds=0.02))
        await machine.start()
        await machine.submit_utterance("từ Hồ Gươm đến Văn Miếu", confidence=0.95)

        assert sink.fillers, "câu lấp im lặng không được đánh dấu"
        assert all("chờ em một chút" in text for text in sink.fillers)
        # Và chỉ đúng nó: câu trả lời đi sau không được mang dấu này.
        answers = [text for text in sink.said if text not in sink.fillers]
        assert answers, "không có câu trả lời nào sau câu lấp im lặng"

    async def test_a_lookup_inside_the_window_says_nothing_extra(self) -> None:
        """A provider that answers quickly would make the line pure chatter.

        Deliberately not an instantaneous fake: a lookup that finishes before
        the event loop turns would pass this even with no threshold at all, so
        it has to take long enough to prove the threshold is being read.
        """
        machine, sink, _ = self._machine(0.05, ConversationConfig(thinking_filler_seconds=0.6))
        await machine.start()
        await machine.submit_utterance("từ Hồ Gươm đến Văn Miếu", confidence=0.95)

        assert not sink.said_matching("chờ em một chút")


class GreedyExtractor:
    """Reads a destination out of anything, the way a model sometimes does.

    Faithful to the reported failure: the turn that answers the vehicle
    question also, spuriously, looks like an address.
    """

    async def extract(self, utterance: str, snapshot, vehicles):
        from src.core.engine.conversation import KeywordExtractor

        base = await KeywordExtractor().extract(utterance, snapshot, vehicles)
        if base.destination_text is None:
            return replace(base, destination_text=utterance)
        return base


def build_with_extractor(extractor) -> tuple[ConversationMachine, RecordingSink]:
    providers = build_providers()
    sink = RecordingSink()
    machine = ConversationMachine(
        call_id="CA-20260814-VEHICLE",
        actor=CUSTOMER,
        tools=ToolRegistry(providers, QueueStore()),
        sink=sink,
        config=ConversationConfig(),
        started_at=1_770_000_000_000,
        extractor=extractor,
        now_ms=lambda: FIXED_NOW_MS,
    )
    return machine, sink


class TestAnsweringTheQuestionAsked:
    """A turn that answers AloSM's question is not also raw material.

    Reported from a live call: saying "xe 4 chỗ" sent the conversation back to
    the destination, which the customer had already confirmed. The turn went to
    `_fill_slots` like any other, an extractor read an address out of it, and
    `_fill_slots` writes its result over the slot — `confirmed` and all.
    """

    async def _at_the_vehicle_question(self, extractor=None):
        machine, sink = build_with_extractor(extractor)
        await machine.start()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        assert sink.said_matching("4 chỗ hay 7 chỗ"), "setup did not reach the vehicle question"
        return machine, sink

    async def test_choosing_a_vehicle_does_not_undo_a_confirmed_destination(self) -> None:
        # A reader that finds an address in "xe 4 chỗ". The keyword reader does
        # not, which is why this needs stating explicitly — the field report
        # came from a call running a model, and a model did.
        machine, _sink = await self._at_the_vehicle_question(GreedyExtractor())

        await machine.submit_utterance("xe 4 chỗ", confidence=0.95)

        assert machine.snapshot.destination.confirmed, (
            "an answer about the vehicle discarded the address the customer had confirmed"
        )
        assert machine.snapshot.vehicle_id is not None

    async def test_a_turn_naming_a_vehicle_and_an_address_still_fills_the_slot(self) -> None:
        """The guard is narrow: it only applies when a vehicle is what was asked."""
        machine, _sink = await started()
        await machine.submit_utterance("đặt xe 4 chỗ từ Hồ Gươm đến Times City")

        assert machine.snapshot.pickup.raw is not None
        assert machine.snapshot.destination.raw is not None


class TestAskingAgainDiffers:
    """Repeating a sentence verbatim is what makes an agent sound like a recording.

    Each attempt has to narrow the question or offer a way out, because a caller
    who did not understand the first phrasing will not understand it repeated.
    """

    async def test_each_re_ask_says_something_new(self) -> None:
        machine, sink = build(ConversationConfig(handoff_offer_after_failures=5))
        await machine.start()

        for _ in range(3):
            await machine.submit_utterance("Alo alo nghe rõ không")

        asked = [line for line in sink.said if "ạ" in line and "chuyển" not in line]
        assert len(set(asked)) == len(asked), f"the same line was repeated: {asked}"

    async def test_the_last_offer_is_one_that_does_not_need_hearing(self) -> None:
        """A caller who cannot be heard cannot be helped by another question."""
        machine, sink = build(ConversationConfig(handoff_offer_after_failures=5))
        await machine.start()

        for _ in range(3):
            await machine.submit_utterance("Alo alo nghe rõ không")

        assert sink.said_matching("gõ")

    def test_asking_past_the_last_variant_keeps_the_most_helpful_one(self) -> None:
        from src.core.engine.conversation import prompts

        assert prompts.ask_intent(99) == prompts.ask_intent(2)
        assert prompts.not_understood(99) == prompts.not_understood(2)
        # And a negative attempt is the opening line, not an index error.
        assert prompts.ask_intent(-1) == prompts.ask_intent(0)


class TestScopeGuard:
    """Requests outside booking/fare are refused outright (mentor scope).

    The refusal must not hand off to a human, must not advance the intent
    attempts toward one, and must run before the extractor so an out-of-scope
    turn carrying an address is not read as a booking (``_ensure_intent``'s
    UNKNOWN → BOOK_RIDE fallback).
    """

    async def test_out_of_scope_question_is_refused_and_stays_on_the_call(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Thời tiết hôm nay thế nào")

        assert sink.said[-1] == SCOPE_REFUSAL
        assert machine.snapshot.intent is Intent.UNKNOWN
        assert machine.snapshot.intent_attempts == 0
        assert sink.handoffs == []
        assert sink.bookings == []

    async def test_out_of_scope_question_with_an_address_is_not_read_as_a_booking(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Thời tiết ở Hồ Gươm")

        assert sink.said[-1] == SCOPE_REFUSAL
        assert machine.snapshot.intent is Intent.UNKNOWN
        assert machine.snapshot.pickup.raw is None
        assert machine.snapshot.pickup.candidates == []

    async def test_a_booking_mention_always_wins_over_scope_keywords(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Trời mưa quá, đặt xe giúp tôi")

        assert SCOPE_REFUSAL not in sink.said
        assert machine.snapshot.intent is Intent.BOOK_RIDE
        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP

    async def test_refusal_can_be_disabled(self) -> None:
        machine, sink = build(config=ConversationConfig(scope_guard_enabled=False))
        await machine.start()
        await machine.submit_utterance("Thời tiết hôm nay thế nào")

        assert sink.said[-1] != SCOPE_REFUSAL
        # Falls back to today's ask-again path (which eventually reaches HITL).
        assert machine.snapshot.intent_attempts == 1


class TestRepeatRequest:
    """Asking to hear the question again must not fill a slot."""

    async def test_repeating_while_collecting_pickup_sets_no_address(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Tôi muốn đặt xe")
        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP
        asked = sink.said[-1]

        await machine.submit_utterance("Bạn nhắc lại giúp tôi")

        # The regression: this used to be geocoded into a pickup.
        assert machine.snapshot.pickup.raw is None
        assert machine.snapshot.pickup.selected is None
        assert machine.snapshot.pickup.candidates == []
        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP
        assert sink.said[-1] == asked

    async def test_repeating_while_collecting_destination_sets_no_address(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm")
        await machine.submit_utterance("xác nhận")
        assert machine.snapshot.status is CallStatus.COLLECTING_DESTINATION
        asked = sink.said[-1]

        await machine.submit_utterance("nhắc lại")

        assert machine.snapshot.destination.raw is None
        assert machine.snapshot.destination.selected is None
        assert machine.snapshot.status is CallStatus.COLLECTING_DESTINATION
        assert sink.said[-1] == asked

    async def test_repeating_does_not_count_as_a_recognition_failure(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Tôi muốn đặt xe")
        before = machine.snapshot.recognition_failures

        await machine.submit_utterance("nhắc lại")

        # Nothing failed to be recognised; the customer just missed the audio.
        assert machine.snapshot.recognition_failures == before

    async def test_repeating_a_readback_does_not_confirm_it(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP

        await machine.submit_utterance("bạn nhắc lại")

        assert machine.snapshot.pickup.confirmed is False
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP

    async def test_a_place_that_merely_resembles_a_repeat_is_still_looked_up(self) -> None:
        """The guard must not swallow an answer."""
        machine, _ = await started()
        await machine.submit_utterance("Tôi muốn đặt xe")

        await machine.submit_utterance("Hồ Gươm")

        assert machine.snapshot.pickup.raw == "Hồ Gươm"


async def booked() -> tuple[ConversationMachine, RecordingSink]:
    """A call that has already produced a ride."""
    machine, sink = await started()
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    await machine.submit_utterance("xác nhận")
    await machine.submit_utterance("xác nhận")
    await machine.submit_utterance("xe 4 chỗ")
    await machine.submit_utterance("đi luôn")
    await machine.submit_utterance("Xác nhận.")
    assert machine.snapshot.trip_reference is not None
    return machine, sink


class TestSpokenEndOfCall:
    """Saying «kết thúc cuộc gọi» asks the question the button always asked."""

    async def test_asking_to_hang_up_does_not_hang_up_yet(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Tôi muốn đặt xe")

        await machine.submit_utterance("Kết thúc cuộc gọi")

        assert machine.snapshot.end_request is EndRequest.PENDING
        assert "phải không ạ" in sink.said[-1]

    async def test_the_request_never_reaches_the_geocoder(self) -> None:
        """The «Ban nhạc Lai Anh Thuận» class of bug, one phrase further on."""
        machine, _ = await started()
        await machine.submit_utterance("Tôi muốn đặt xe")
        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP

        await machine.submit_utterance("Thôi kết thúc cuộc gọi nhé")

        assert machine.snapshot.pickup.raw is None
        assert machine.snapshot.pickup.candidates == []
        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP

    async def test_yes_confirms_and_leaves_the_hang_up_to_the_client(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Kết thúc cuộc gọi")

        await machine.submit_utterance("đúng rồi")

        assert machine.snapshot.end_request is EndRequest.CONFIRMED
        assert "xin chào" in sink.said[-1].lower()

    async def test_no_resumes_the_question_that_was_interrupted(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Tôi muốn đặt xe")
        asked = sink.said[-1]

        await machine.submit_utterance("Kết thúc cuộc gọi")
        await machine.submit_utterance("không")

        assert machine.snapshot.end_request is EndRequest.NONE
        # Back on the pickup question, not on "do you want to hang up?".
        assert sink.said[-1] == asked
        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP

    async def test_an_answer_that_is_neither_clears_the_question_and_is_heard(self) -> None:
        """The fail-safe direction is not to hang up."""
        machine, _ = await started()
        await machine.submit_utterance("Tôi muốn đặt xe")
        await machine.submit_utterance("Kết thúc cuộc gọi")

        await machine.submit_utterance("Hồ Gươm")

        assert machine.snapshot.end_request is EndRequest.NONE
        assert machine.snapshot.pickup.raw == "Hồ Gươm"

    async def test_asking_for_a_human_while_the_question_stands_clears_it(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Kết thúc cuộc gọi")

        await machine.submit_utterance("Cho tôi gặp tổng đài viên")

        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
        assert machine.snapshot.end_request is EndRequest.NONE

    async def test_repeating_the_question_says_the_question_again(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Kết thúc cuộc gọi")
        question = sink.said[-1]

        await machine.submit_utterance("nhắc lại")

        assert sink.said[-1] == question
        assert machine.snapshot.end_request is EndRequest.PENDING


class TestSpokenCancel:
    """«Hủy chuyến» means one thing before a ride exists and another after."""

    async def test_cancelling_before_a_ride_asks_the_same_question(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Tôi muốn đặt xe")

        await machine.submit_utterance("Thôi hủy chuyến")

        assert machine.snapshot.end_request is EndRequest.PENDING
        assert "phải không ạ" in sink.said[-1]

    async def test_cancelling_a_booked_ride_goes_to_a_human(self) -> None:
        """AloSM has no cancel tool, so it must not accept the request."""
        machine, sink = await booked()

        await machine.submit_utterance("Hủy chuyến")

        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
        assert machine.snapshot.handoff_reason is HandoffReason.UNSUPPORTED_REQUEST
        assert machine.snapshot.end_request is EndRequest.NONE
        assert any("không tự hủy được" in line for line in sink.said)

    async def test_hanging_up_after_a_ride_says_the_ride_is_safe(self) -> None:
        machine, sink = await booked()

        await machine.submit_utterance("Kết thúc cuộc gọi")

        assert machine.snapshot.end_request is EndRequest.PENDING
        assert "không bị ảnh hưởng" in sink.said[-1]
        assert "bắt đầu lại từ đầu" not in sink.said[-1]

    async def test_the_spoken_question_never_reads_the_booking_key_aloud(self) -> None:
        """``trip_reference`` is a 250-character composite idempotency key.

        Speaking it is absurd, and speaking a shortened form would have the
        caller quoting a code that is not the one on file. The screen shows the
        short reference; the sentence says only that the ride is safe.
        """
        machine, sink = await booked()

        await machine.submit_utterance("Kết thúc cuộc gọi")

        assert machine.snapshot.trip_reference not in sink.said[-1]
        assert len(sink.said[-1]) < 160

    async def test_a_bare_no_is_still_a_denial_not_a_cancellation(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP

        await machine.submit_utterance("không")

        assert machine.snapshot.end_request is EndRequest.NONE
        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP


class TestSelfIntroduction:
    """«AloSM là ai / làm được gì» is answered, then the call resumes.

    This is the one question outside booking and fare that AloSM should not
    refuse: the scope guard's "xin lỗi, tôi chỉ hỗ trợ đặt xe" is both a
    refusal and, awkwardly, the answer. It is also the question a first-time
    caller is most likely to open with, so the intro must not cost an intent
    attempt or spend a human.
    """

    async def test_who_are_you_gets_an_introduction_rather_than_the_refusal(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Bạn là ai vậy")

        assert SELF_INTRO_IDENTITY in sink.said
        assert SCOPE_REFUSAL not in sink.said
        assert sink.handoffs == []
        assert machine.snapshot.intent_attempts == 0

    async def test_what_can_you_do_names_booking_and_the_fare_quote(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Bạn làm được gì thế")

        assert SELF_INTRO_CAPABILITY in sink.said
        assert "đặt xe" in SELF_INTRO_CAPABILITY
        assert "giá cước" in SELF_INTRO_CAPABILITY

    async def test_the_intro_is_followed_by_the_question_that_was_pending(self) -> None:
        # Mid-booking the intro must not re-ask a slot already filled. Here the
        # car class is the open question, so that is what comes back.
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.submit_utterance("xác nhận")
        await machine.submit_utterance("xác nhận")
        assert sink.said[-1] == ASK_VEHICLE

        await machine.submit_utterance("Mà bạn là ai thế")

        assert sink.said[-2] == SELF_INTRO_IDENTITY
        assert sink.said[-1] == ASK_VEHICLE

    async def test_the_intro_does_not_become_what_nhac_lai_repeats(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.submit_utterance("xác nhận")
        await machine.submit_utterance("xác nhận")
        await machine.submit_utterance("Bạn làm được gì")

        await machine.submit_utterance("nhắc lại giúp tôi")

        assert sink.said[-1] == ASK_VEHICLE

    async def test_the_intro_never_swallows_a_booking_in_the_same_turn(self) -> None:
        # "Đặt xe … mà bạn là ai" is a booking. Losing the addresses to a
        # friendly introduction would cost the customer the whole turn.
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City, mà bạn là ai")

        assert SELF_INTRO_IDENTITY not in sink.said
        assert machine.snapshot.pickup.raw is not None

    async def test_the_greeting_is_not_repeated_after_an_opening_intro(self) -> None:
        # "AloSM xin nghe" is how the phone is answered. Hearing it a second
        # time reads as the call having restarted — and the top of the call is
        # exactly where this question gets asked.
        machine, sink = await started()
        await machine.submit_utterance("Bạn là ai")

        assert sink.said.count(GREETING) == 1
        assert sink.said[-1] == ask_intent(1)

    async def test_the_intro_is_spoken_but_changes_nothing_about_the_call(self) -> None:
        machine, sink = await started()
        before = machine.snapshot

        await machine.submit_utterance("Giới thiệu về bạn đi")

        assert machine.snapshot.status is before.status
        assert machine.snapshot.intent is before.intent
        assert sink.bookings == []
        assert sink.handoffs == []
