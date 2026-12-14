"""Only a turn that is *nothing but* a yes books the ride.

``detect_affirmation`` finds a yes-word anywhere in a sentence. At a read-back
that is fine; at the fare offer it booked a real ride for "ừ để tôi hỏi chồng",
"đồ vô dụng" ("dụng" folds to "dung", which is "đúng") and "đúng là đắt thật".
"""

from __future__ import annotations

import pytest

from src.core.engine.domain import CallStatus, SlotKind
from src.core.nlu.confirmation import is_plain_acceptance
from tests.test_core.engine.test_machine import started


async def at_the_offer():
    machine, sink = await started()
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    await machine.confirm_slot(SlotKind.PICKUP)
    await machine.confirm_slot(SlotKind.DESTINATION)
    await machine.submit_utterance("xe 4 chỗ")
    await machine.submit_utterance("đi luôn bây giờ")
    assert machine.snapshot.status is CallStatus.READY_TO_BOOK
    return machine, sink


HEDGES = [
    "ừ để tôi hỏi chồng",
    "đồ vô dụng",
    "vô dụng",
    "xác nhận lại giá giúp tôi",
    "khoan đã xác nhận cái gì",
    "đúng là đắt thật",
    "thế cũng được",
    "thôi được rồi",
    "đúng rồi sao lâu thế",
    "ừ nhanh lên",
    "ừ thì đặt",
    "đắt quá",
    "đúng không?",
]

YESES = [
    "ok",
    "oke",
    "Ok đặt đi",
    "Xác nhận.",
    "được",
    "được rồi",
    "vâng",
    "Vâng, tôi xác nhận đặt xe",
    "ừ",
    "đúng rồi",
    "đồng ý",
    "chốt",
    "đặt luôn",
    "đặt đi nhé",
    "okie",
    "yes",
    "dạ vâng ạ",
    "chính xác",
]


class TestTheFareOffer:
    @pytest.mark.parametrize("utterance", HEDGES)
    async def test_a_hedge_does_not_book(self, utterance: str) -> None:
        machine, _ = await at_the_offer()

        await machine.submit_utterance(utterance)

        assert machine.snapshot.status is CallStatus.READY_TO_BOOK

    @pytest.mark.parametrize("utterance", HEDGES)
    async def test_a_hedge_is_answered_with_the_quote_not_silence(self, utterance: str) -> None:
        machine, sink = await at_the_offer()
        before = len(sink.said)

        await machine.submit_utterance(utterance)

        assert len(sink.said) > before
        assert "Cước tạm tính" in sink.said[-1]

    @pytest.mark.parametrize("utterance", YESES)
    async def test_a_plain_yes_books(self, utterance: str) -> None:
        machine, _ = await at_the_offer()

        await machine.submit_utterance(utterance)

        assert machine.snapshot.status is CallStatus.COMPLETED

    async def test_a_yes_that_carries_a_change_makes_the_change_instead_of_booking(self) -> None:
        machine, _ = await at_the_offer()

        await machine.submit_utterance("ừ, đổi sang xe 7 chỗ")

        assert machine.snapshot.status is CallStatus.READY_TO_BOOK
        assert machine.snapshot.vehicle_id == "suv7"

    @pytest.mark.parametrize("utterance", ["không", "không đặt", "chưa đâu", "thôi không đặt"])
    async def test_a_no_does_not_book(self, utterance: str) -> None:
        machine, _ = await at_the_offer()

        await machine.submit_utterance(utterance)

        assert machine.snapshot.status is not CallStatus.COMPLETED

    async def test_a_clean_yes_with_a_driver_instruction_still_gets_the_extra_request_reply(self) -> None:
        machine, sink = await at_the_offer()

        await machine.submit_utterance("Xác nhận, nhưng đón tôi cách đó 2 km")

        assert machine.snapshot.status is CallStatus.READY_TO_BOOK
        assert "yêu cầu" in sink.said[-1].lower() or "tài xế" in sink.said[-1].lower()


class TestPlainAcceptance:
    @pytest.mark.parametrize("utterance", YESES)
    def test_yes(self, utterance: str) -> None:
        assert is_plain_acceptance(utterance)

    @pytest.mark.parametrize("utterance", [*HEDGES, "không", "ừm", "ờ", "rồi", "đi", "đặt xe cho bạn tôi"])
    def test_not_yes(self, utterance: str) -> None:
        assert not is_plain_acceptance(utterance)

    @pytest.mark.parametrize("typed", ["dong y", "xac nhan", "dat di", "duoc roi"])
    def test_a_yes_typed_without_diacritics_is_still_a_yes(self, typed: str) -> None:
        assert is_plain_acceptance(typed)

    def test_expensive_is_not_book_when_the_diacritics_are_there(self) -> None:
        assert not is_plain_acceptance("đắt")
        assert is_plain_acceptance("đặt")

    def test_a_long_rambling_turn_is_not_a_yes_even_if_it_starts_with_one(self) -> None:
        assert not is_plain_acceptance("ok ok ok ok ok ok ok ok ok ok")
