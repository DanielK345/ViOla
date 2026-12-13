"""Rules that the legacy BookingTask NLU had and the ported engine NLU lacked.

Found by ``scripts/nlu_differential.py``; each case below was a real disagreement.
"""

from __future__ import annotations

import pytest

from src.core.engine.domain import CallStatus, VehicleOption
from src.core.nlu.address_extraction import extract_addresses
from src.core.nlu.vehicle_match import detect_vehicle
from tests.test_voice_agent.test_booking_core import _runtime, _until_quoted

VEHICLES = [
    VehicleOption(id="MOTORBIKE", label="Xe máy", seats=1, base_fare=1, per_km=1),
    VehicleOption(id="CAR_4", label="Xe 4 chỗ", seats=4, base_fare=1, per_km=1),
]


@pytest.mark.parametrize("utterance", ["cúp máy đi", "gác máy nhé", "không cúp máy nhé"])
def test_hanging_up_is_not_a_motorbike(utterance: str) -> None:
    assert detect_vehicle(utterance, VEHICLES) is None
    assert detect_vehicle("xe máy", VEHICLES) == "MOTORBIKE"


@pytest.mark.parametrize(
    ("utterance", "pickup", "destination"),
    [
        ("Đi từ VinUni đến Hồ Gươm bằng xe bốn chỗ", "VinUni", "Hồ Gươm"),
        ("Từ VinUni đến Hồ Gươm với ô tô bốn chỗ", "VinUni", "Hồ Gươm"),
        ("Cho tôi xe bốn chỗ, ờ, đi từ, ừm, VinUni tới Hồ Gươm.", "VinUni", "Hồ Gươm"),
        ("Từ, VinUni tới Hồ Gươm; đặt giúp tôi", "VinUni", "Hồ Gươm"),
    ],
)
def test_a_route_keeps_the_vehicle_and_the_hesitations_out_of_the_address(
    utterance: str, pickup: str, destination: str
) -> None:
    found = extract_addresses(utterance)
    assert (found.pickup, found.destination) == (pickup, destination)


@pytest.mark.parametrize(
    "utterance",
    [
        "Tôi xác nhận đặt xe, nhưng hãy đón tôi cách đó 2km",
        "đúng rồi, nhưng bảo tài xế mang theo nước",
    ],
)
async def test_a_yes_that_carries_another_request_does_not_book(utterance: str) -> None:
    runtime = _runtime()
    await _until_quoted(runtime)
    await runtime.machine.submit_utterance(utterance)
    assert runtime.snapshot.status is CallStatus.READY_TO_BOOK and runtime.sink.booking is None
    assert any("xác nhận" in line for line in runtime.sink.spoken[-1:])


@pytest.mark.parametrize("utterance", ["Xác nhận.", "đúng rồi", "ok đặt đi"])
async def test_a_plain_yes_still_books(utterance: str) -> None:
    runtime = _runtime()
    await _until_quoted(runtime)
    await runtime.machine.submit_utterance(utterance)
    assert runtime.snapshot.status is CallStatus.COMPLETED and runtime.sink.booking is not None
