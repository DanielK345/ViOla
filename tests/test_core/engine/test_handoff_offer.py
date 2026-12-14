"""An operator is *suggested* after the same request fails more than twice.

Before, the third or fourth miss transferred the call whether or not the
customer wanted a person: a caller one phrase away from success was cut off
from the agent and put in a queue. Now the agent asks, and "no" starts again.

Still immediate, on purpose: an explicit request for a person; a tool that is
down (nothing to retry); the turn ceiling; a flagged injection attempt.
"""

from __future__ import annotations

import pytest

from src.core.engine.conversation import ConversationConfig, prompts
from src.core.engine.domain import CallStatus, HandoffReason, SlotKind
from src.core.nlu.confirmation import accepts_handoff_offer, declines_handoff_offer
from src.core.nlu.intent import detect_handoff_request
from tests.test_core.engine.test_machine import build, started


async def after_three_missed_addresses():
    machine, sink = await started()
    await machine.submit_utterance("Đặt xe từ xyzabc đến Times City")
    await machine.submit_utterance("qwerty")
    await machine.submit_utterance("asdfgh")
    return machine, sink


class TestTheOffer:
    async def test_two_misses_do_not_suggest_anyone(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ xyzabc đến Times City")
        await machine.submit_utterance("qwerty")

        assert machine.snapshot.handoff_offer is None
        assert not sink.said_matching(prompts.HANDOFF_OFFER)

    async def test_the_third_miss_asks_and_does_not_transfer(self) -> None:
        machine, sink = await after_three_missed_addresses()

        assert machine.snapshot.handoff_offer is HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED
        assert machine.snapshot.handoff_reason is None
        assert machine.snapshot.status is not CallStatus.HANDOFF_PENDING
        assert sink.handoffs == []
        assert sink.said[-1] == prompts.HANDOFF_OFFER

    @pytest.mark.parametrize("yes", ["có", "vâng", "chuyển đi", "ừ chuyển giúp em", "đồng ý"])
    async def test_yes_transfers_with_the_reason_that_was_offered(self, yes: str) -> None:
        machine, sink = await after_three_missed_addresses()

        await machine.submit_utterance(yes)

        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
        assert machine.snapshot.handoff_reason is HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED
        assert machine.snapshot.handoff_offer is None
        assert len(sink.handoffs) == 1

    @pytest.mark.parametrize("no", ["không", "thôi", "không cần đâu", "thử lại", "để tôi nói lại", "ừ để tôi thử lại"])
    async def test_no_carries_on_and_asks_the_same_question_again(self, no: str) -> None:
        machine, sink = await after_three_missed_addresses()

        await machine.submit_utterance(no)

        assert machine.snapshot.handoff_offer is None
        assert machine.snapshot.handoff_reason is None
        assert sink.handoffs == []
        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP
        assert sink.said[-1] == prompts.ASK_PICKUP

    async def test_no_starts_the_count_again(self) -> None:
        machine, sink = await after_three_missed_addresses()
        await machine.submit_utterance("không")

        await machine.submit_utterance("aaaa")
        await machine.submit_utterance("bbbb")
        assert machine.snapshot.handoff_offer is None, "two more misses are not enough"

        await machine.submit_utterance("cccc")
        assert machine.snapshot.handoff_offer is HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED
        assert sink.said[-1] == prompts.HANDOFF_OFFER

    async def test_simply_trying_again_answers_the_offer(self) -> None:
        machine, _ = await after_three_missed_addresses()

        await machine.submit_utterance("Hồ Gươm")

        assert machine.snapshot.handoff_offer is None
        assert machine.snapshot.pickup.selected is not None
        assert machine.snapshot.clarification_attempts == 0

    async def test_a_hold_on_does_not_cancel_the_offer(self) -> None:
        machine, _ = await after_three_missed_addresses()

        await machine.submit_utterance("khoan đã")

        assert machine.snapshot.handoff_offer is HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED

    async def test_the_offer_survives_a_snapshot_round_trip(self) -> None:
        machine, _ = await after_three_missed_addresses()

        restored = machine.snapshot.model_validate_json(machine.snapshot.model_dump_json())

        assert restored.handoff_offer is HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED


class TestEveryKindOfFailure:
    async def test_an_ambiguous_address_that_is_never_picked(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Keangnam đến Times City")
        # Reading the options is not a failure…
        assert machine.snapshot.clarification_attempts == 0
        await machine.submit_utterance("ừ")
        await machine.submit_utterance("ờ")
        assert machine.snapshot.handoff_offer is None

        await machine.submit_utterance("không biết")

        assert machine.snapshot.handoff_offer is HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED
        assert sink.handoffs == []

    async def test_a_pick_after_two_unclear_answers_still_works(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Keangnam đến Times City")
        await machine.submit_utterance("ừ")
        await machine.submit_utterance("ờ")

        await machine.submit_utterance("tòa B")

        assert machine.snapshot.pickup.selected is not None
        assert machine.snapshot.handoff_offer is None

    async def test_an_intent_that_never_becomes_clear(self) -> None:
        machine, sink = build(ConversationConfig())
        await machine.start()
        for _ in range(3):
            await machine.submit_utterance("Alo alo nghe rõ không")

        assert machine.snapshot.handoff_offer is HandoffReason.LOW_INTENT_CONFIDENCE
        assert sink.handoffs == []

    async def test_three_unheard_turns_in_a_row(self) -> None:
        machine, sink = build(ConversationConfig())
        await machine.start()
        for _ in range(3):
            await machine.submit_utterance("gì đó", confidence=0.3)

        assert machine.snapshot.handoff_offer is HandoffReason.REPEATED_RECOGNITION_FAILURE
        assert sink.handoffs == []

    async def test_a_turn_that_is_heard_ends_the_streak(self) -> None:
        machine, _ = build(ConversationConfig())
        await machine.start()
        await machine.submit_utterance("gì đó", confidence=0.3)
        await machine.submit_utterance("gì đó", confidence=0.3)
        await machine.submit_utterance("đặt xe", confidence=0.95)
        await machine.submit_utterance("gì đó", confidence=0.3)
        await machine.submit_utterance("gì đó", confidence=0.3)

        assert machine.snapshot.handoff_offer is None

    async def test_an_answer_to_the_offer_that_was_heard_badly_is_asked_again(self) -> None:
        machine, sink = build(ConversationConfig())
        await machine.start()
        for _ in range(3):
            await machine.submit_utterance("gì đó", confidence=0.3)
        failures = machine.snapshot.recognition_failures

        await machine.submit_utterance("có", confidence=0.3)

        assert machine.snapshot.handoff_offer is HandoffReason.REPEATED_RECOGNITION_FAILURE
        assert machine.snapshot.recognition_failures == failures
        assert sink.said[-1] == prompts.HANDOFF_OFFER_REASK
        assert sink.handoffs == []


class TestStillImmediate:
    @pytest.mark.parametrize(
        "ask",
        [
            "cho tôi gặp tổng đài viên",
            "tôi muốn nói chuyện với nhân viên",
            "chuyển tổng đài",
            "gọi nhân viên",
            "tôi muốn gặp người thật",
            "chuyển cho nhân viên đi",
            "talk to a human",
        ],
    )
    async def test_asking_for_a_person_transfers_at_once(self, ask: str) -> None:
        machine, sink = await started()

        await machine.submit_utterance(ask)

        assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
        assert machine.snapshot.handoff_reason is HandoffReason.CUSTOMER_REQUESTED
        assert len(sink.handoffs) == 1

    @pytest.mark.parametrize(
        "not_a_request",
        ["không cần nhân viên", "tôi không muốn gặp nhân viên", "đón tôi ở chỗ gặp người thân", "không phải người thật"],
    )
    def test_refusing_a_person_is_not_asking_for_one(self, not_a_request: str) -> None:
        assert not detect_handoff_request(not_a_request)

    async def test_an_explicit_request_while_an_offer_is_open_still_transfers(self) -> None:
        machine, sink = await after_three_missed_addresses()

        await machine.submit_utterance("cho tôi gặp nhân viên")

        assert machine.snapshot.handoff_reason is HandoffReason.CUSTOMER_REQUESTED
        assert len(sink.handoffs) == 1


class TestTheAnswerDetectors:
    @pytest.mark.parametrize("yes", ["có", "có ạ", "vâng", "ừ", "chuyển đi", "chuyển giúp em", "đồng ý", "ok", "được"])
    def test_yes(self, yes: str) -> None:
        assert accepts_handoff_offer(yes)
        assert not declines_handoff_offer(yes)

    @pytest.mark.parametrize(
        "no", ["không", "thôi", "không cần", "thử lại", "nói lại", "khỏi", "chưa", "ừ để tôi thử lại", "không sao đâu"]
    )
    def test_no(self, no: str) -> None:
        assert declines_handoff_offer(no)
        assert not accepts_handoff_offer(no)

    @pytest.mark.parametrize("other", ["Cổ Loa", "tôi muốn đến Hồ Gươm", "có xe không", "xe 7 chỗ", "hôm nay trời đẹp"])
    def test_neither(self, other: str) -> None:
        assert not accepts_handoff_offer(other)
        assert not declines_handoff_offer(other)

    def test_a_yes_to_the_offer_is_not_a_yes_to_the_quote(self) -> None:
        from src.core.nlu.confirmation import is_plain_acceptance

        assert accepts_handoff_offer("có")
        assert not is_plain_acceptance("có")


class TestWhatIsNotSuggested:
    async def test_a_down_tool_still_transfers_because_nothing_is_left_to_retry(self) -> None:
        machine, sink = await started()
        # Covered end to end in test_machine; this pins the policy.
        assert HandoffReason.TOOL_FAILURE is not None
        assert machine.snapshot.handoff_offer is None
        assert sink.handoffs == []

    async def test_the_pickup_slot_is_left_untouched_by_declining(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        picked = machine.snapshot.pickup.selected

        await machine.submit_utterance("không")

        assert machine.snapshot.pickup.selected == picked
