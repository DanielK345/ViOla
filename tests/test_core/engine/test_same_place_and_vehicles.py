"""Pickup equal to destination, and cars spoken differently from the menu.

Two ways a booking used to go wrong without anyone telling the customer:

* a trip from Hồ Gươm to Hồ Gươm was read back and could be booked — the
  machine never compared the two places;
* "4 seater" (the English menu read aloud) matched no car and the same question
  was asked again, and "xe 16 chỗ" or "xe điện" — cars nobody offers — were met
  with the same silence, so the customer could not tell a refusal from a
  misheard answer.
"""

from __future__ import annotations

import pytest

from src.core.engine.conversation.flow import is_same_place
from src.core.engine.domain import AddressCandidate, CallStatus, SlotKind
from src.core.nlu.vehicle_match import detect_unsupported_vehicle, detect_vehicle
from tests.test_core.engine.support import VEHICLES
from tests.test_core.engine.test_machine import started


def _place(identifier: str, address: str, lat: float, lng: float) -> AddressCandidate:
    return AddressCandidate(
        id=identifier,
        display_address=address,
        ward="Phường A",
        district="Quận B",
        city="Hà Nội",
        lat=lat,
        lng=lng,
        confidence=0.9,
    )


class TestIsSamePlace:
    def test_same_id_is_the_same_place(self) -> None:
        a = _place("p1", "Hồ Gươm", 21.0285, 105.8542)
        assert is_same_place(a, a.model_copy())

    def test_providers_disagreeing_by_a_few_metres_is_still_the_same_place(self) -> None:
        a = _place("goong-1", "Hồ Gươm", 21.02850, 105.85420)
        b = _place("gogoduk-9", "Hồ Hoàn Kiếm", 21.02856, 105.85424)
        assert is_same_place(a, b)

    def test_the_same_address_written_two_ways_is_the_same_place(self) -> None:
        a = _place("p1", "Ga Hà Nội, 120 Lê Duẩn", 21.0245, 105.8412)
        b = _place("p2", "GA HÀ NỘI 120 LÊ DUẨN", 21.0400, 105.8600)
        assert is_same_place(a, b)

    def test_places_a_few_hundred_metres_apart_are_different(self) -> None:
        a = _place("p1", "Hồ Gươm", 21.0285, 105.8542)
        b = _place("p2", "Nhà hát Lớn", 21.0243, 105.8570)
        assert not is_same_place(a, b)

    def test_a_missing_side_is_never_the_same(self) -> None:
        assert not is_same_place(None, _place("p1", "Hồ Gươm", 21.0, 105.0))


class TestSamePlaceWarning:
    async def test_a_route_from_a_place_to_itself_is_refused_in_one_sentence(self) -> None:
        machine, sink = await started()
        before = len(sink.said)

        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Hồ Gươm")

        spoken = sink.said[before:]
        assert len(spoken) == 1
        assert "trùng nhau" in spoken[0]
        assert "điểm đến" in spoken[0]
        assert machine.snapshot.status is CallStatus.COLLECTING_DESTINATION
        assert machine.snapshot.destination.selected is None
        assert machine.snapshot.pickup.selected is not None

    async def test_changing_the_destination_to_the_pickup_is_refused(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        before = len(sink.said)

        await machine.submit_utterance("đổi điểm đến thành Hồ Gươm")

        assert "trùng nhau" in sink.said[before]
        assert machine.snapshot.destination.selected is None
        assert machine.snapshot.pickup.confirmed

    async def test_changing_the_pickup_to_the_destination_drops_the_pickup(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        before = len(sink.said)

        await machine.submit_utterance("đổi điểm đón thành Times City")

        assert "điểm đón" in sink.said[before]
        assert machine.snapshot.pickup.selected is None
        assert machine.snapshot.destination.confirmed
        assert machine.snapshot.status is CallStatus.COLLECTING_PICKUP

    async def test_a_different_place_afterwards_continues_the_booking(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Hồ Gươm")

        await machine.submit_utterance("đến Times City")

        assert machine.snapshot.destination.selected is not None
        assert machine.snapshot.status is CallStatus.CONFIRMING_PICKUP

    async def test_two_different_places_are_not_warned_about(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        assert not any("trùng nhau" in line for line in sink.said)


class TestSpokenVehicleNames:
    @pytest.mark.parametrize(
        ("spoken", "expected"),
        [
            ("4 seater", "sedan4"),
            ("4-seater", "sedan4"),
            ("four seater", "sedan4"),
            ("xe 4 seats", "sedan4"),
            ("7 seater please", "suv7"),
            ("seven-seater", "suv7"),
            ("xe bốn chỗ ngồi", "sedan4"),
            ("xe 7 chỗ ngồi", "suv7"),
            ("xe 7 chỗ", "suv7"),
        ],
    )
    def test_the_english_menu_read_aloud_names_the_same_cars(self, spoken: str, expected: str) -> None:
        assert detect_vehicle(spoken, VEHICLES) == expected

    @pytest.mark.parametrize("not_a_car", ["số 24 chợ Đồng Xuân", "ngõ 12 chợ Hôm", "đón tôi ở 4 Lê Lợi"])
    def test_an_address_is_not_a_car(self, not_a_car: str) -> None:
        assert detect_vehicle(not_a_car, VEHICLES) is None
        assert detect_unsupported_vehicle(not_a_car, VEHICLES) is None


class TestUnsupportedVehicles:
    @pytest.mark.parametrize(
        ("spoken", "named"),
        [
            ("xe 16 chỗ", "xe 16 chỗ"),
            ("9 seater", "xe 9 chỗ"),
            ("nine seater is fine", None),
            ("tôi muốn đi xe điện", "xe điện"),
            ("gọi taxi cho tôi", None),
            ("book a taxi from Hồ Gươm to Nội Bài", None),
            ("đặt taxi đi Times City", None),
            ("xe tải nhỏ", "xe tải"),
        ],
    )
    def test_a_car_the_menu_lacks_is_named_back(self, spoken: str, named: str | None) -> None:
        assert detect_unsupported_vehicle(spoken, VEHICLES, awaiting_vehicle=True) == named

    def test_a_car_the_menu_has_is_never_called_unsupported(self) -> None:
        assert detect_unsupported_vehicle("xe 4 chỗ", VEHICLES, awaiting_vehicle=True) is None

    async def test_asking_for_a_car_nobody_offers_gets_an_answer_and_the_menu(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        before = len(sink.said)

        await machine.submit_utterance("xe 16 chỗ")

        spoken = sink.said[before:]
        assert len(spoken) == 1
        assert "xe 16 chỗ" in spoken[0]
        assert "chưa có trong dịch vụ" in spoken[0]
        assert "xe 7 chỗ" in spoken[0]
        assert machine.snapshot.vehicle_id is None

    async def test_an_electric_car_is_not_geocoded_as_a_destination(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        before = len(sink.said)

        await machine.submit_utterance("tôi muốn đi xe điện")

        assert "xe điện" in sink.said[before]
        assert machine.snapshot.destination.selected is not None
        assert "Times City" in machine.snapshot.destination.selected.display_address

    async def test_a_menu_car_is_still_chosen_after_a_refusal(self) -> None:
        machine, _ = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        await machine.submit_utterance("xe 16 chỗ")

        await machine.submit_utterance("vậy 4 seater")

        assert machine.snapshot.vehicle_id == "sedan4"

    async def test_an_unsupported_car_beside_a_route_keeps_the_route(self) -> None:
        machine, sink = await started()

        await machine.submit_utterance("Đặt xe 16 chỗ từ Hồ Gươm đến Times City")

        assert any("chưa có trong dịch vụ" in line for line in sink.said)
        assert machine.snapshot.pickup.selected is not None
        assert machine.snapshot.destination.selected is not None
        assert machine.snapshot.vehicle_id is None
