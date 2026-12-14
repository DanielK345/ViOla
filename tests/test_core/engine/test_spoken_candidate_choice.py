"""A caller who only has a voice can pick one of the addresses read out.

The machine read "A, hay B" and nothing but the on-screen buttons could answer:
"tòa B", "cái thứ hai" and "cái đầu tiên" were asked about again until the
failure ceiling handed the call to an operator.
"""

from __future__ import annotations

import pytest

from src.core.engine.domain import CallStatus, SlotKind
from src.core.nlu.candidate_choice import choose_among
from tests.test_core.engine.test_machine import started

TOA = ["Keangnam Landmark 72 — Tòa A, Phạm Hùng", "Keangnam Landmark 72 — Tòa B, Phạm Hùng"]
LE_LOI = ["123 Lê Lợi, Bến Nghé", "15 Lê Lợi, Vĩnh Ninh"]
HAI_BA = ["Quận Hai Bà Trưng, Phố Huế", "Quận Hoàn Kiếm, Phố Huế"]


class TestTheChooser:
    @pytest.mark.parametrize(
        ("utterance", "options", "expected"),
        [
            ("tòa B", TOA, 1),
            ("Tòa A", TOA, 0),
            ("chọn tòa B giúp em", TOA, 1),
            ("b", TOA, 1),
            ("cái thứ hai", TOA, 1),
            ("cái đầu tiên", TOA, 0),
            ("thứ nhất", TOA, 0),
            ("một", TOA, 0),
            ("số 2", TOA, 1),
            ("em chọn cái thứ nhất nhé", TOA, 0),
            ("cái cuối", TOA, 1),
            ("cái sau", TOA, 1),
            ("không phải cái đầu", TOA, 1),
            ("không phải tòa A", TOA, 1),
            ("đâu phải cái đầu tiên", TOA, 1),
            ("không phải, tòa B", TOA, 1),
            ("số 15", LE_LOI, 1),
            ("Vĩnh Ninh", LE_LOI, 1),
            ("Bến Nghé ạ", LE_LOI, 0),
            ("cái thứ hai", LE_LOI, 1),
            ("Hoàn Kiếm", HAI_BA, 1),
            ("Hai Bà Trưng", HAI_BA, 0),
            ("cái thứ hai", HAI_BA, 1),
        ],
    )
    def test_the_option_meant(self, utterance: str, options: list[str], expected: int) -> None:
        assert choose_among(utterance, options).index == expected

    @pytest.mark.parametrize(
        "utterance",
        ["vâng", "vâng ạ", "ừ", "ok", "cái nào cũng được", "không biết", "hôm nay trời đẹp", "cái thứ ba", "không phải, ờ"],
    )
    def test_anything_not_unmistakable_is_not_a_choice(self, utterance: str) -> None:
        choice = choose_among(utterance, TOA)
        assert choice.index is None and not choice.none_of_them

    @pytest.mark.parametrize("utterance", ["cả hai đều sai", "không phải cái nào", "không cái nào đúng", "sai hết"])
    def test_refusing_every_option(self, utterance: str) -> None:
        assert choose_among(utterance, TOA).none_of_them

    def test_a_polite_particle_is_not_the_letter_a(self) -> None:
        assert choose_among("vâng ạ", TOA).index is None

    def test_one_option_is_never_a_choice(self) -> None:
        assert choose_among("cái đầu", TOA[:1]).index is None


class TestAtTheMachine:
    async def at_the_pickup_choice(self):
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Keangnam đến Times City")
        assert machine.snapshot.pickup.selected is None
        assert len(machine.snapshot.pickup.candidates) == 2
        return machine, sink

    async def test_the_options_are_read_with_numbers_a_caller_can_answer_with(self) -> None:
        _, sink = await self.at_the_pickup_choice()

        spoken = sink.said[-1]
        assert "Thứ nhất" in spoken and "Thứ hai" in spoken
        assert "Tòa A" in spoken and "Tòa B" in spoken
        assert "chọn thứ mấy" in spoken

    @pytest.mark.parametrize(
        ("utterance", "tower"),
        [
            ("tòa B", "Tòa B"),
            ("Tòa B ạ", "Tòa B"),
            ("cái thứ hai", "Tòa B"),
            ("thứ hai", "Tòa B"),
            ("cái đầu tiên", "Tòa A"),
            ("cái đầu", "Tòa A"),
            ("tòa A", "Tòa A"),
            ("không phải cái đầu", "Tòa B"),
        ],
    )
    async def test_a_spoken_pick_selects_and_asks_for_the_usual_confirmation(self, utterance: str, tower: str) -> None:
        machine, sink = await self.at_the_pickup_choice()

        await machine.submit_utterance(utterance)

        assert machine.snapshot.pickup.selected is not None
        assert tower in machine.snapshot.pickup.selected.display_address
        # Choosing is not confirming: the read-back still has to be accepted.
        assert machine.snapshot.pickup.confirmed is False
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP
        assert tower in sink.said[-1]

    async def test_a_pick_resets_the_failure_count(self) -> None:
        machine, _ = await self.at_the_pickup_choice()
        await machine.submit_utterance("ừ")
        assert machine.snapshot.clarification_attempts >= 2

        await machine.submit_utterance("tòa B")

        assert machine.snapshot.clarification_attempts == 0

    async def test_an_unclear_answer_is_asked_again_with_the_options(self) -> None:
        machine, sink = await self.at_the_pickup_choice()

        await machine.submit_utterance("ừ")

        assert machine.snapshot.pickup.selected is None
        assert "chưa rõ anh chị chọn" in sink.said[-1]
        assert "Tòa A" in sink.said[-1] and "Tòa B" in sink.said[-1]

    async def test_refusing_every_option_asks_for_something_more_specific(self) -> None:
        machine, sink = await self.at_the_pickup_choice()

        await machine.submit_utterance("không phải cái nào cả")

        assert machine.snapshot.pickup.candidates == []
        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP
        assert "cụ thể hơn" in sink.said[-1]

    async def test_a_new_place_is_a_correction_not_an_answer(self) -> None:
        machine, _ = await self.at_the_pickup_choice()

        await machine.submit_utterance("đón tôi từ Hồ Gươm")

        assert machine.snapshot.pickup.selected is not None
        assert "Hồ" in machine.snapshot.pickup.selected.display_address

    async def test_a_destination_can_be_picked_by_voice_too(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Lê Lợi")
        await machine.confirm_slot(SlotKind.PICKUP)
        assert len(machine.snapshot.destination.candidates) == 2

        await machine.submit_utterance("số 15")

        assert machine.snapshot.destination.selected is not None
        assert "15 Lê Lợi" in machine.snapshot.destination.selected.display_address

    async def test_a_pick_that_repeats_the_pickup_is_refused_like_a_typed_one(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Keangnam đến Keangnam")
        # Both are ambiguous; picking the same tower for both must not stand.
        await machine.submit_utterance("tòa B")
        await machine.confirm_slot(SlotKind.PICKUP)
        before = len(sink.said)
        await machine.submit_utterance("tòa B")

        assert machine.snapshot.destination.selected is None
        assert any("trùng" in line or "cùng" in line for line in sink.said[before:])
