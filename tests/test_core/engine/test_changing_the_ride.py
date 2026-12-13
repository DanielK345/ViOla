"""Changing the ride, at any step, right up to the confirmation.

Nothing about a ride is settled until the customer confirms it, so the address,
the car and the pickup time all stay editable until then. This file holds that
as one property rather than as a note on each command: the matrix below walks
every state the conversation passes through and changes each of the three from
each of them.

Two of the nine used to fail silently. A time said early — while an address was
still being read back — was dropped, and the customer was asked for it again two
questions later. A different car named after one was chosen was ignored outright,
at the scheduling question and at the offer both.

The safety rules the fix rests on, pinned at the bottom:

* a change is applied only from a turn that actually names the thing, so an
  unrelated sentence cannot move the state;
* a turn that also names an address never changes the *time*, because a
  normalized address can carry something clock-shaped ("số 8H" strips to "8h")
  and a car sent at an hour nobody said is worse than a time re-asked;
* changing the car at the offer re-prices it, because the fare depends on it.
"""

from __future__ import annotations

import pytest

from src.core.engine.domain import CallStatus, ScheduleKind, SlotKind
from tests.test_core.engine.test_machine import RecordingSink, started

#: Every state a booking passes through before the confirmation.
STAGES = (
    "CONFIRMING_PICKUP",
    "CONFIRMING_DESTINATION",
    "SELECTING_VEHICLE",
    "COLLECTING_SCHEDULE",
    "READY_TO_BOOK",
)


async def at(stage: str) -> tuple[object, RecordingSink]:
    """A call parked at ``stage``, driven there the way a customer would."""
    machine, sink = await started()
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    if stage == "CONFIRMING_PICKUP":
        return machine, sink
    await machine.confirm_slot(SlotKind.PICKUP)
    if stage == "CONFIRMING_DESTINATION":
        return machine, sink
    await machine.confirm_slot(SlotKind.DESTINATION)
    if stage == "SELECTING_VEHICLE":
        return machine, sink
    await machine.choose_vehicle("sedan4")
    if stage == "COLLECTING_SCHEDULE":
        return machine, sink
    await machine.choose_schedule(ScheduleKind.NOW)
    assert machine.snapshot.status is CallStatus.READY_TO_BOOK
    return machine, sink


@pytest.mark.parametrize("stage", STAGES)
class TestAnythingIsStillChangeable:
    async def test_the_destination_can_be_replaced(self, stage: str) -> None:
        machine, _ = await at(stage)
        before = machine.snapshot.destination.selected

        await machine.submit_utterance("đổi điểm đến sang Nội Bài")

        after = machine.snapshot.destination
        assert after.raw == "Nội Bài" or (
            after.selected is not None and (before is None or after.selected.id != before.id)
        )

    async def test_the_car_can_be_replaced(self, stage: str) -> None:
        machine, _ = await at(stage)
        before = machine.snapshot.vehicle_id

        await machine.submit_utterance("cho tôi xe 7 chỗ")

        assert machine.snapshot.vehicle_id == "suv7"
        assert machine.snapshot.vehicle_id != before or before == "suv7"

    async def test_the_pickup_time_can_be_named(self, stage: str) -> None:
        machine, _ = await at(stage)
        before = machine.snapshot.schedule

        await machine.submit_utterance("8 giờ tối")

        schedule = machine.snapshot.schedule
        assert schedule is not None
        assert schedule.kind is ScheduleKind.LATER
        assert before is None or schedule.display != before.display


class TestTheChangeIsNeverGuessed:
    async def test_an_address_turn_does_not_move_the_pickup_time(self) -> None:
        """ "số 8H Trần Hưng Đạo" strips to "so 8h ...", which is clock-shaped."""
        machine, _ = await at("READY_TO_BOOK")
        before = machine.snapshot.schedule

        await machine.submit_utterance("đổi điểm đón sang số 8H Trần Hưng Đạo")

        assert machine.snapshot.schedule == before

    async def test_a_turn_naming_a_car_and_an_address_applies_both(self) -> None:
        machine, _ = await at("READY_TO_BOOK")

        await machine.submit_utterance("cho tôi xe 7 chỗ đi Nội Bài")

        assert machine.snapshot.vehicle_id == "suv7"
        assert machine.snapshot.destination.raw == "Nội Bài"

    async def test_changing_the_car_at_the_offer_reprices_it(self) -> None:
        """The fare depends on the car, so re-saying the old price would lie."""
        machine, _ = await at("READY_TO_BOOK")
        before = machine.snapshot.fare
        assert before is not None

        await machine.submit_utterance("cho tôi xe 7 chỗ")

        after = machine.snapshot.fare
        assert after is not None
        assert after.vehicle_id == "suv7"
        assert after.amount != before.amount
        assert machine.snapshot.status is CallStatus.READY_TO_BOOK

    async def test_the_confirmation_still_closes_the_ride(self) -> None:
        """Editable until confirmed — and not after."""
        machine, sink = await at("READY_TO_BOOK")
        await machine.confirm_booking()
        booked = sink.bookings[0]

        assert await machine.submit_utterance("cho tôi xe 7 chỗ") is False
        assert machine.snapshot.vehicle_id == booked.fare.vehicle_id
        assert len(sink.bookings) == 1
