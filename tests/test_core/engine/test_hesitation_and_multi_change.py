"""Hesitation must not change what a customer meant, and a correction must land.

Two families of turn that used to go wrong quietly:

* "Đặt 4 seater từ VinUni đến ... uhhhh, Times City" — the pause was sent to
  the geocoder as part of the address, and "4 seater" was ignored;
* "đổi điểm đón thành Bạch Mai và điểm đến thành Nội Bài" — the pickup took the
  value "Bạch Mai và điểm đến thành Nội Bài", so the geocoder moved the *pickup*
  to the destination and the destination never changed.
"""

from __future__ import annotations

import pytest

from src.core.engine.domain import CallStatus, SlotKind
from src.core.nlu.address_extraction import extract_addresses
from tests.test_core.engine.test_machine import started


class TestHesitationInsideARoute:
    @pytest.mark.parametrize(
        "utterance",
        [
            "Đặt 4 seater từ VinUni đến ... uhhhh, Times City",
            "Đặt xe từ VinUni đến uhm Times City",
            "đặt xe từ, ừm, VinUni đến, ờ, Times City",
            "từ VinUni, um, đến Times City nhé",
            "Đặt xe từ VinUni đến... uh... Times City",
            "Đặt xe từ VinUni đến êêê Times City",
            "đặt xe từ Vin Uni đến, uhhhh... Times City".replace("Vin Uni", "VinUni"),
            "đặt xe từ VinUni đến Times City, hmm",
        ],
    )
    def test_a_pause_is_not_part_of_either_address(self, utterance: str) -> None:
        places = extract_addresses(utterance)

        assert places.pickup == "VinUni"
        assert places.destination == "Times City"

    def test_a_pause_before_the_only_place_named_is_dropped(self) -> None:
        assert extract_addresses("đi từ ... ờ ... VinUni").pickup == "VinUni"

    def test_a_word_that_merely_contains_a_filler_is_left_alone(self) -> None:
        places = extract_addresses("đặt xe từ Umbrella Coffee đến Êm Ái Spa")

        assert places.pickup == "Umbrella Coffee"
        assert places.destination == "Êm Ái Spa"

    @pytest.mark.parametrize(
        "utterance",
        [
            "đặt xe từ VinUni đến Times City bằng 4 seater",
            "đặt xe từ VinUni đến Times City, 4 seater",
            "đặt xe từ VinUni đến Times City, xe 4 chỗ",
            "đặt xe từ VinUni đến Times City với xe bốn chỗ",
        ],
    )
    def test_a_car_named_after_the_route_is_not_part_of_the_destination(self, utterance: str) -> None:
        assert extract_addresses(utterance).destination == "Times City"

    async def test_the_turn_still_books_the_same_route_and_car(self) -> None:
        machine, sink = await started()

        await machine.submit_utterance("Đặt 4 seater từ Hồ Gươm đến ... uhhhh, Times City")

        snapshot = machine.snapshot
        assert snapshot.vehicle_id == "sedan4"
        assert snapshot.pickup.raw == "Hồ Gươm"
        assert snapshot.destination.raw == "Times City"
        assert snapshot.status is CallStatus.CONFIRMING_PICKUP
        assert sink.said[-1].startswith("Điểm đón là")

    async def test_a_hesitation_alone_does_not_start_a_search(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm")
        before = len(sink.said)

        await machine.submit_utterance("đến ... uhhhh ...")

        assert machine.snapshot.destination.selected is None
        assert not any("Em chưa tìm được địa chỉ" in line for line in sink.said[before:])


class TestSeveralChangesInOneBreath:
    @pytest.mark.parametrize(
        ("utterance", "pickup", "destination"),
        [
            ("đổi điểm đón thành Bạch Mai và điểm đến thành Nội Bài", "Bạch Mai", "Nội Bài"),
            ("đổi điểm đến thành Nội Bài và điểm đón thành Bạch Mai", "Bạch Mai", "Nội Bài"),
            ("đổi điểm đón thành Bạch Mai, điểm đến thành Nội Bài, xe 7 chỗ", "Bạch Mai", "Nội Bài"),
            ("điểm đón là Bạch Mai điểm đến là Nội Bài", "Bạch Mai", "Nội Bài"),
            ("đổi điểm đến sang Nội Bài rồi đổi điểm đón sang Bạch Mai", "Bạch Mai", "Nội Bài"),
            ("đổi điểm đến thành Nội Bài và đổi xe sang 7 chỗ", None, "Nội Bài"),
            ("đổi điểm đón thành Bạch Mai", "Bạch Mai", None),
            ("đón tôi ở Bạch Mai thay vì Hồ Gươm", "Bạch Mai", None),
            ("khoan đã, đổi điểm đến thành Nội Bài", None, "Nội Bài"),
        ],
    )
    def test_each_place_is_read_into_its_own_slot(self, utterance: str, pickup: str | None, destination: str | None) -> None:
        places = extract_addresses(utterance)

        assert places.pickup == pickup
        assert places.destination == destination

    async def _ready(self):
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        await machine.submit_utterance("xe 4 chỗ")
        await machine.submit_utterance("đi luôn")
        assert machine.snapshot.status is CallStatus.READY_TO_BOOK
        return machine, sink

    async def test_changing_only_the_pickup_leaves_the_rest_alone(self) -> None:
        machine, _ = await self._ready()

        await machine.submit_utterance("đổi điểm đón thành Bạch Mai")

        snapshot = machine.snapshot
        assert "Bạch Mai" in snapshot.pickup.selected.display_address
        assert "Times City" in snapshot.destination.selected.display_address
        assert snapshot.destination.confirmed
        assert snapshot.vehicle_id == "sedan4"

    async def test_changing_pickup_and_destination_together_changes_exactly_those_two(self) -> None:
        machine, _ = await self._ready()

        await machine.submit_utterance("đổi điểm đón thành Bạch Mai và điểm đến thành Nội Bài")

        snapshot = machine.snapshot
        assert "Bạch Mai" in snapshot.pickup.selected.display_address
        assert "Nội Bài" in snapshot.destination.selected.display_address
        assert not snapshot.pickup.confirmed
        assert not snapshot.destination.confirmed
        assert snapshot.vehicle_id == "sedan4"

    async def test_changing_all_three_changes_all_three(self) -> None:
        machine, _ = await self._ready()

        await machine.submit_utterance("đổi điểm đón thành Bạch Mai, điểm đến thành Nội Bài, xe 7 chỗ")

        snapshot = machine.snapshot
        assert "Bạch Mai" in snapshot.pickup.selected.display_address
        assert "Nội Bài" in snapshot.destination.selected.display_address
        assert snapshot.vehicle_id == "suv7"

    async def test_changing_the_destination_and_the_car_leaves_the_pickup_confirmed(self) -> None:
        machine, _ = await self._ready()

        await machine.submit_utterance("đổi điểm đến thành Nội Bài và đổi xe sang 7 chỗ")

        snapshot = machine.snapshot
        assert "Hồ Hoàn Kiếm" in snapshot.pickup.selected.display_address
        assert snapshot.pickup.confirmed
        assert "Nội Bài" in snapshot.destination.selected.display_address
        assert snapshot.vehicle_id == "suv7"

    async def test_the_changed_places_are_read_back_before_the_ride_is_priced_again(self) -> None:
        machine, sink = await self._ready()

        await machine.submit_utterance("đổi điểm đón thành Bạch Mai và điểm đến thành Nội Bài")

        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP
        assert sink.said[-1].startswith("Điểm đón là")
        assert machine.snapshot.fare is None or machine.snapshot.status is not CallStatus.READY_TO_BOOK


class TestChangeWithoutAValue:
    async def _ready(self):
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        await machine.submit_utterance("xe 4 chỗ")
        await machine.submit_utterance("đi luôn")
        return machine, sink

    @pytest.mark.parametrize(
        ("utterance", "cleared", "kept"),
        [
            ("tôi muốn đổi điểm đón", SlotKind.PICKUP, SlotKind.DESTINATION),
            ("đổi điểm đến", SlotKind.DESTINATION, SlotKind.PICKUP),
            ("sửa lại điểm đến giúp tôi", SlotKind.DESTINATION, SlotKind.PICKUP),
        ],
    )
    async def test_asking_to_change_a_place_asks_for_the_new_one(
        self, utterance: str, cleared: SlotKind, kept: SlotKind
    ) -> None:
        machine, sink = await self._ready()
        before = len(sink.said)

        await machine.submit_utterance(utterance)

        assert getattr(machine.snapshot, cleared.value).selected is None
        assert getattr(machine.snapshot, kept.value).confirmed
        assert "địa chỉ nào" in sink.said[before]
        assert "Cước tạm tính" not in sink.said[before]

    async def test_the_next_bare_place_fills_the_slot_that_was_cleared(self) -> None:
        machine, _ = await self._ready()
        await machine.submit_utterance("tôi muốn đổi điểm đón")

        await machine.submit_utterance("Bạch Mai")

        assert "Bạch Mai" in machine.snapshot.pickup.selected.display_address
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP

    async def test_asking_to_change_the_car_without_naming_one_lists_the_cars(self) -> None:
        machine, sink = await self._ready()
        before = len(sink.said)

        await machine.submit_utterance("tôi muốn đổi loại xe")

        assert "loại xe nào" in sink.said[before]
        assert machine.snapshot.vehicle_id == "sedan4"

    async def test_naming_the_car_in_a_change_request_applies_it(self) -> None:
        machine, _ = await self._ready()

        await machine.submit_utterance("đổi xe sang 7 seater")

        assert machine.snapshot.vehicle_id == "suv7"
        assert machine.snapshot.status is CallStatus.READY_TO_BOOK

    async def test_naming_the_wrong_place_picks_the_slot_to_change(self) -> None:
        machine, _ = await self._ready()

        await machine.submit_utterance("không phải Times City mà là Nội Bài")

        assert "Nội Bài" in machine.snapshot.destination.selected.display_address
        assert "Hồ Hoàn Kiếm" in machine.snapshot.pickup.selected.display_address

    async def test_changing_a_place_asked_about_and_the_car_named_applies_the_car(self) -> None:
        machine, _ = await self._ready()

        await machine.submit_utterance("đổi điểm đến và đổi xe sang 7 chỗ")

        assert machine.snapshot.vehicle_id == "suv7"
        assert machine.snapshot.destination.selected is None


class TestBargeInTurns:
    async def test_a_bare_stop_word_is_acknowledged_and_does_not_repeat_the_question(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        before = len(sink.said)

        await machine.submit_utterance("khoan đã")

        assert sink.said[before:] == ["Dạ, anh chị cứ nói ạ."]
        assert machine.snapshot.recognition_failures == 0
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP

    @pytest.mark.parametrize("utterance", ["đợi đã", "ừm khoan", "chờ chút", "à khoan đã..."])
    async def test_other_ways_of_saying_hold_on_are_acknowledged_too(self, utterance: str) -> None:
        machine, sink = await started()
        before = len(sink.said)

        await machine.submit_utterance(utterance)

        assert sink.said[before:] == ["Dạ, anh chị cứ nói ạ."]

    async def test_a_stop_word_before_an_instruction_is_not_the_instruction(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        await machine.submit_utterance("xe 4 chỗ")
        await machine.submit_utterance("đi luôn")

        await machine.submit_utterance("khoan đã, đổi điểm đón thành Bạch Mai và điểm đến thành Nội Bài")

        assert "Bạch Mai" in machine.snapshot.pickup.selected.display_address
        assert "Nội Bài" in machine.snapshot.destination.selected.display_address

    async def test_a_stop_word_does_not_hide_a_real_answer_to_the_open_question(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")

        await machine.submit_utterance("khoan, đúng rồi")

        assert machine.snapshot.pickup.confirmed

    def test_a_place_that_starts_like_a_stop_word_is_not_stripped(self) -> None:
        assert extract_addresses("đặt xe từ Chờ Xe Bus 24 đến Times City").pickup == "Chờ Xe Bus 24"

    async def test_a_bare_hesitation_is_not_a_stop_word(self) -> None:
        """"ừm" is an unreadable answer, not a request to be heard.

        It must keep spending the question's own retry budget — the schedule
        question gives up after three — instead of being met with a cheerful
        "cứ nói ạ" forever.
        """
        machine, sink = await started()
        before = len(sink.said)

        await machine.submit_utterance("ừm")

        assert "cứ nói ạ" not in sink.said[before]
