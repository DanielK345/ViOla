"""The widget's "Chuyển / Thử lại" buttons, and coming back from the operator queue.

The offer used to be answerable only by voice. A customer looking at the screen
had nothing to tap, and once the call was in the queue there was no way back:
the assistant stayed silent even for someone who had found the address
themselves and no longer wanted to wait for a person.
"""

from __future__ import annotations

import pytest

from src.core.engine.conversation import ConversationConfig, ConversationMachine, prompts
from src.core.engine.domain import CallStatus, HandoffReason
from src.core.nlu.confirmation import asks_to_return_to_assistant
from tests.test_core.engine.support import FakeQueue as QueueStore
from tests.test_core.engine.support import FakeTools as ToolRegistry
from tests.test_core.engine.support import build_providers
from tests.test_core.engine.test_machine import CUSTOMER, FIXED_NOW_MS, RecordingSink


class Queue:
    """Stands in for the operator queue: ``released`` is what the real one decides."""

    def __init__(self, *, released: bool = True, fails: bool = False) -> None:
        self.released = released
        self.fails = fails
        self.calls = 0

    async def cancel(self) -> bool:
        self.calls += 1
        if self.fails:
            raise RuntimeError("queue unreachable")
        return self.released


def build(queue: Queue | None) -> tuple[ConversationMachine, RecordingSink]:
    sink = RecordingSink()
    machine = ConversationMachine(
        call_id="CA-20261214-BACK",
        actor=CUSTOMER,
        tools=ToolRegistry(build_providers(), QueueStore()),
        sink=sink,
        config=ConversationConfig(),
        started_at=1_770_000_000_000,
        now_ms=lambda: FIXED_NOW_MS,
        cancel_handoff=queue.cancel if queue is not None else None,
    )
    return machine, sink


async def after_three_missed_addresses(queue: Queue | None = None):
    machine, sink = build(queue)
    await machine.start()
    await machine.submit_utterance("Đặt xe từ xyzabc đến Times City")
    await machine.submit_utterance("qwerty")
    await machine.submit_utterance("asdfgh")
    assert machine.snapshot.handoff_offer is not None
    return machine, sink


async def waiting_for_an_operator(queue: Queue):
    machine, sink = build(queue)
    await machine.start()
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    await machine.submit_utterance("Cho tôi gặp tổng đài viên")
    assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
    return machine, sink


class TestTheOfferButtons:
    async def test_chuyen_transfers_with_the_reason_offered(self) -> None:
        machine, sink = await after_three_missed_addresses()

        assert await machine.answer_handoff_offer(True)

        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
        assert machine.snapshot.handoff_reason is HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED
        assert machine.snapshot.handoff_offer is None
        assert len(sink.handoffs) == 1

    async def test_thu_lai_asks_the_same_question_and_starts_the_count_again(self) -> None:
        machine, sink = await after_three_missed_addresses()

        assert await machine.answer_handoff_offer(False)

        assert machine.snapshot.handoff_offer is None
        assert machine.snapshot.handoff_reason is None
        assert machine.snapshot.recognition_failures == 0
        assert machine.snapshot.clarification_attempts == 0
        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP
        assert sink.said[-1] == prompts.ASK_PICKUP
        assert sink.handoffs == []

    async def test_the_button_is_shown_in_the_transcript_as_what_was_said(self) -> None:
        machine, _ = await after_three_missed_addresses()
        await machine.answer_handoff_offer(False)

        assert prompts.CHOSE_RETRY in [entry.text for entry in machine.transcript]

    async def test_a_second_tap_changes_nothing(self) -> None:
        machine, sink = await after_three_missed_addresses()
        await machine.answer_handoff_offer(True)

        assert not await machine.answer_handoff_offer(True)
        assert not await machine.answer_handoff_offer(False)
        assert len(sink.handoffs) == 1

    async def test_a_tap_with_no_offer_on_the_table_is_refused(self) -> None:
        machine, sink = build(None)
        await machine.start()
        said = list(sink.said)

        assert not await machine.answer_handoff_offer(True)
        assert not await machine.answer_handoff_offer(False)
        assert sink.said == said
        assert machine.snapshot.status is not CallStatus.HANDOFF_PENDING


class TestComingBack:
    async def test_the_button_leaves_the_queue_and_asks_where_the_booking_stood(self) -> None:
        queue = Queue()
        machine, sink = await waiting_for_an_operator(queue)

        assert await machine.resume_from_handoff()

        assert queue.calls == 1
        assert machine.snapshot.status is not CallStatus.HANDOFF_PENDING
        assert machine.snapshot.handoff_reason is None
        assert prompts.RESUMED_FROM_HANDOFF in sink.said
        # The pickup was read back and not yet confirmed, so that is asked again.
        assert sink.said[-1].startswith("Điểm đón là"), sink.said[-1]
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP
        assert machine.snapshot.pickup.raw is not None, "the booking so far must survive the wait"

    async def test_after_coming_back_the_booking_carries_on(self) -> None:
        machine, sink = await waiting_for_an_operator(Queue())
        await machine.resume_from_handoff()

        await machine.submit_utterance("xác nhận")
        await machine.submit_utterance("xác nhận")

        assert machine.snapshot.pickup.confirmed and machine.snapshot.destination.confirmed
        assert sink.said_matching("4 chỗ hay 7 chỗ")

    @pytest.mark.parametrize(
        "phrase",
        [
            "thôi không cần tổng đài nữa",
            "khỏi chuyển nữa",
            "hủy chuyển tổng đài đi",
            "tôi tự đặt được rồi",
            "quay lại trợ lý",
            "không cần nhân viên đâu",
        ],
    )
    async def test_saying_so_does_the_same(self, phrase: str) -> None:
        queue = Queue()
        machine, sink = await waiting_for_an_operator(queue)

        assert await machine.submit_utterance(phrase)

        assert queue.calls == 1
        assert machine.snapshot.status is not CallStatus.HANDOFF_PENDING
        assert prompts.RESUMED_FROM_HANDOFF in sink.said

    @pytest.mark.parametrize("phrase", ["alo", "bao lâu nữa", "tôi đang chờ", "giữ máy nhé", "xe đâu rồi", "xác nhận"])
    async def test_anything_else_stays_silent_and_in_the_queue(self, phrase: str) -> None:
        queue = Queue()
        machine, sink = await waiting_for_an_operator(queue)
        said = list(sink.said)

        assert not await machine.submit_utterance(phrase)

        assert queue.calls == 0
        assert sink.said == said
        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING

    async def test_an_operator_who_got_there_first_keeps_the_call(self) -> None:
        queue = Queue(released=False)
        machine, sink = await waiting_for_an_operator(queue)

        assert await machine.resume_from_handoff()

        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
        assert machine.snapshot.handoff_reason is not None
        assert sink.said[-1] == prompts.RESUME_TAKEN

    async def test_an_unreachable_queue_is_said_out_loud_and_changes_nothing(self) -> None:
        machine, sink = await waiting_for_an_operator(Queue(fails=True))

        assert await machine.resume_from_handoff()

        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
        assert sink.said[-1] == prompts.RESUME_UNAVAILABLE

    async def test_without_a_queue_to_leave_coming_back_is_refused_in_words(self) -> None:
        machine, sink = await waiting_for_an_operator(Queue())
        machine._cancel_handoff = None  # a text-only session has no queue to leave

        assert await machine.resume_from_handoff()
        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
        assert sink.said[-1] == prompts.RESUME_UNAVAILABLE

    async def test_once_an_operator_is_on_the_call_it_cannot_be_taken_back(self) -> None:
        queue = Queue()
        machine, sink = await waiting_for_an_operator(queue)
        await machine.mark_human_active()
        said = list(sink.said)

        assert not await machine.resume_from_handoff()
        assert not await machine.submit_utterance("thôi không cần tổng đài nữa")

        assert queue.calls == 0
        assert sink.said == said
        assert machine.snapshot.status is CallStatus.HUMAN_ACTIVE

    async def test_a_call_that_was_never_handed_off_is_untouched(self) -> None:
        queue = Queue()
        machine, sink = build(queue)
        await machine.start()
        said = list(sink.said)

        assert not await machine.resume_from_handoff()
        assert queue.calls == 0
        assert sink.said == said

    async def test_a_second_handoff_is_possible_after_coming_back(self) -> None:
        machine, sink = await waiting_for_an_operator(Queue())
        await machine.resume_from_handoff()

        await machine.submit_utterance("cho tôi gặp người thật")

        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
        assert len(sink.handoffs) == 2


class TestThePhrases:
    @pytest.mark.parametrize(
        "phrase",
        ["thôi không cần tổng đài nữa", "khỏi chuyển nữa", "tôi tự đặt", "quay lại trợ lý", "hủy chuyển"],
    )
    def test_leaving_the_queue(self, phrase: str) -> None:
        assert asks_to_return_to_assistant(phrase)

    @pytest.mark.parametrize(
        "phrase",
        ["alo", "bao lâu nữa", "tôi đang chờ", "chờ tổng đài", "giữ máy", "cho tôi gặp tổng đài viên", "xe 4 chỗ"],
    )
    def test_waiting_or_asking_for_a_person_is_not_leaving(self, phrase: str) -> None:
        assert not asks_to_return_to_assistant(phrase)
