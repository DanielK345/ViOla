"""A bare place said after "chưa tìm được địa chỉ" is searched, not ignored.

The slot already held the failed text, so the machine took it as "answered" and
asked the same question again until the turn ceiling handed the call over.
"""

from __future__ import annotations

import pytest

from src.core.engine.domain import CallStatus, HandoffReason, SlotKind
from src.core.nlu.address_extraction import address_or_none
from tests.test_core.engine.test_machine import started


class TestAnswerAfterAMiss:
    async def test_a_bare_place_after_a_failed_pickup_is_searched(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ xyzabc đến Times City")
        assert machine.snapshot.pickup.selected is None

        await machine.submit_utterance("Hồ Gươm")

        assert machine.snapshot.pickup.selected is not None
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP
        assert "Hồ Hoàn Kiếm" in sink.said[-1]

    async def test_it_works_after_several_misses_in_a_row(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ xyzabc đến Times City")
        await machine.submit_utterance("qwerty")
        await machine.submit_utterance("Hồ Gươm")

        assert machine.snapshot.pickup.selected is not None
        assert machine.snapshot.pickup.raw == "Hồ Gươm"

    async def test_a_failed_destination_is_retried_too(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến xyzabc")
        await machine.confirm_slot(SlotKind.PICKUP)
        assert machine.snapshot.status is CallStatus.COLLECTING_DESTINATION

        await machine.submit_utterance("Times City")

        assert machine.snapshot.destination.selected is not None

    async def test_every_miss_counts_and_the_third_suggests_an_operator_instead_of_looping(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ xyzabc đến Times City")
        for word in ("qwerty", "asdfgh"):
            await machine.submit_utterance(word)

        assert machine.snapshot.handoff_offer is HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED
        # Suggested, not forced: nobody has been transferred.
        assert machine.snapshot.handoff_reason is None

    async def test_a_recovered_search_does_not_leave_the_counter_behind(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ xyzabc đến Times City")
        await machine.submit_utterance("Hồ Gươm")

        assert machine.snapshot.handoff_reason is None


class TestNonAnswers:
    @pytest.mark.parametrize("reply", ["không biết", "ờ", "chịu", "để xem", "không nhớ nữa"])
    async def test_a_reply_that_names_no_place_is_not_searched(self, reply: str) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ xyzabc đến Times City")
        misses = machine.snapshot.clarification_attempts
        raw = machine.snapshot.pickup.raw

        await machine.submit_utterance(reply)

        assert machine.snapshot.pickup.raw == raw
        assert machine.snapshot.clarification_attempts == misses
        assert all("chưa tìm được địa chỉ" not in line for line in sink.said[-2:])

    @pytest.mark.parametrize("phrase", ["không biết", "chịu", "để xem", "chưa có ạ", "quên rồi"])
    def test_these_are_never_a_place(self, phrase: str) -> None:
        assert address_or_none(phrase) is None

    @pytest.mark.parametrize("place", ["Không Quân", "Phố Chẳng Biết", "Hồ Gươm"])
    def test_a_place_that_contains_those_words_is_kept(self, place: str) -> None:
        assert address_or_none(place) == place
