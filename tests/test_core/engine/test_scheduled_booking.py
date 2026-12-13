"""Asking when the customer wants the car, and booking for that time.

The question sits between the vehicle and the fare offer, because the offer is
where the customer says yes and it has to read the pickup time back to them
first. These tests hold that order, the read-back, and the two ways the answer
arrives: spoken, or from the buttons on the call screen.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from src.core.engine.conversation import next_action
from src.core.engine.conversation.policy import ActionKind
from src.core.engine.conversation.schedule import VN_TZ
from src.core.engine.domain import CallStatus, HandoffReason, ScheduleKind, SlotKind
from tests.test_core.engine.test_machine import FIXED_NOW_MS, RecordingSink, build, started


async def at_the_schedule_question() -> tuple[object, RecordingSink]:
    machine, sink = await started()
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    await machine.confirm_slot(SlotKind.PICKUP)
    await machine.confirm_slot(SlotKind.DESTINATION)
    await machine.choose_vehicle("sedan4")
    assert sink.said_matching("bây giờ hay hẹn giờ"), "setup did not reach the question"
    return machine, sink


def local_hour(schedule) -> tuple[int, int]:
    at = datetime.fromtimestamp(schedule.at_epoch_ms / 1000, VN_TZ)
    return at.hour, at.minute


class TestTheQuestion:
    async def test_it_comes_after_the_car_and_before_the_price(self) -> None:
        machine, sink = await started()
        await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)

        await machine.choose_vehicle("sedan4")

        assert machine.snapshot.status is CallStatus.COLLECTING_SCHEDULE
        assert sink.said_matching("bây giờ hay hẹn giờ")
        assert machine.snapshot.fare is None, "the price is quoted once the time is known"

    async def test_a_fare_question_is_never_asked_when_the_car_arrives(self) -> None:
        """US-05: someone who asked what a route costs is owed the price.

        They are not booking a ride, so there is no pickup time to collect and
        asking for one would be an obstacle between the question and its answer.
        """
        machine, sink = await started()
        await machine.submit_utterance("Từ Hồ Gươm đến Times City hết bao nhiêu tiền")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)

        await machine.choose_vehicle("sedan4")

        assert machine.snapshot.schedule is None
        assert not sink.said_matching("bây giờ hay hẹn giờ")
        assert sink.said_matching("Giá cước tạm tính")


class TestAnsweringItBySpeaking:
    async def test_now_reaches_the_offer_with_an_eta(self) -> None:
        machine, sink = await at_the_schedule_question()

        await machine.submit_utterance("đi luôn")

        assert machine.snapshot.schedule is not None
        assert machine.snapshot.schedule.kind is ScheduleKind.NOW
        assert machine.snapshot.status is CallStatus.READY_TO_BOOK
        assert sink.said_matching("xe tới sau khoảng")

    async def test_a_named_hour_is_read_back_in_the_offer(self) -> None:
        machine, sink = await at_the_schedule_question()

        await machine.submit_utterance("8 giờ tối")

        schedule = machine.snapshot.schedule
        assert schedule is not None
        assert schedule.kind is ScheduleKind.LATER
        assert local_hour(schedule) == (20, 0)
        assert sink.said_matching("xe đón anh chị lúc 20:00 hôm nay")
        assert not sink.said_matching("xe tới sau khoảng"), "an ETA is a lie about a car booked for tonight"

    async def test_an_hour_already_past_is_read_back_as_tomorrow(self) -> None:
        machine, sink = await at_the_schedule_question()

        await machine.submit_utterance("8 giờ")

        assert sink.said_matching("lúc 08:00 ngày mai"), "the customer has to hear the day before confirming it"

    async def test_a_window_without_an_hour_asks_for_the_hour(self) -> None:
        machine, sink = await at_the_schedule_question()

        await machine.submit_utterance("sáng mai")

        assert machine.snapshot.schedule is None
        assert sink.said_matching("sáng mai anh chị muốn đón lúc mấy giờ")

        await machine.submit_utterance("6 giờ")
        schedule = machine.snapshot.schedule
        assert schedule is not None
        assert local_hour(schedule) == (6, 0)

    async def test_a_correction_at_the_question_is_not_swallowed(self) -> None:
        """The customer may fix an address instead of answering.

        Consuming every unreadable turn as a failed answer would cost them the
        correction, so a turn that names no time falls through to normal
        handling and the question is simply asked again.
        """
        machine, _sink = await at_the_schedule_question()

        await machine.submit_utterance("Đổi điểm đón sang Ga Hà Nội")

        assert machine.snapshot.pickup.selected is not None
        assert machine.snapshot.pickup.selected.id == "geo-gahanoi"
        assert machine.snapshot.schedule is None


class TestGivingUpOnTheTime:
    async def test_three_unreadable_answers_fall_back_to_now_out_loud(self) -> None:
        """A call cannot sit on this question forever.

        The fallback is announced and the booking still has to be confirmed, so
        a customer who did want tomorrow can still refuse.
        """
        machine, sink = await at_the_schedule_question()

        for _ in range(3):
            await machine.submit_utterance("ừm")

        assert sink.said_matching("xin phép đặt xe đón ngay bây giờ")
        schedule = machine.snapshot.schedule
        assert schedule is not None and schedule.kind is ScheduleKind.NOW
        assert machine.snapshot.status is CallStatus.READY_TO_BOOK

    async def test_the_wording_changes_between_asks(self) -> None:
        machine, sink = await at_the_schedule_question()
        first = [line for line in sink.said if "hẹn" in line or "mấy giờ" in line]

        await machine.submit_utterance("ừm")

        asked = [line for line in sink.said if "hẹn" in line or "mấy giờ" in line]
        assert len(asked) > len(first)
        assert asked[-1] != asked[0], "asking the same sentence twice sounds like a recording"

    async def test_a_window_answer_is_bound_by_the_same_budget(self) -> None:
        """A window answer is still 'this question', so it is capped too.

        ``_answer_schedule_question`` bumps the counter then checks
        ``> _MAX_SCHEDULE_ASKS``; ``_ask_schedule`` checks ``>=`` on the
        pre-increment value. Those are the same threshold, so once three
        unanswered asks have exhausted the budget, a window answer that arrives
        then must not open a fresh hour question — it falls back to now, exactly
        like an unreadable answer would.
        """
        machine, sink = await at_the_schedule_question()
        await machine.submit_utterance("ừm")  # re-ask #1
        await machine.submit_utterance("ừm")  # re-ask #2
        await machine.submit_utterance("sáng mai")  # window after the budget is gone

        assert sink.said_matching("xin phép đặt xe đón ngay bây giờ")
        assert machine.snapshot.schedule is not None
        assert machine.snapshot.schedule.kind is ScheduleKind.NOW


class TestAnsweringItFromTheCallScreen:
    async def test_the_now_button(self) -> None:
        machine, _sink = await at_the_schedule_question()

        assert await machine.choose_schedule(ScheduleKind.NOW) is True

        assert machine.snapshot.schedule is not None
        assert machine.snapshot.schedule.kind is ScheduleKind.NOW
        assert machine.snapshot.status is CallStatus.READY_TO_BOOK

    async def test_a_time_typed_into_the_field(self) -> None:
        machine, _sink = await at_the_schedule_question()

        assert await machine.choose_schedule(ScheduleKind.LATER, "20:30") is True

        schedule = machine.snapshot.schedule
        assert schedule is not None
        assert local_hour(schedule) == (20, 30)
        assert schedule.display == "20:30 hôm nay"

    @pytest.mark.parametrize("text", ["", "chưa biết", "99:99", "bây giờ"])
    async def test_a_time_the_server_cannot_read_is_reported_unapplied(self, text: str) -> None:
        """The ack says no rather than the machine picking an hour.

        ``"bây giờ"`` is in the list on purpose: it is readable, but it is not a
        scheduled time, and a client that asked for ``LATER`` and got ``NOW``
        would show the customer something they did not choose.
        """
        machine, _sink = await at_the_schedule_question()

        assert await machine.choose_schedule(ScheduleKind.LATER, text) is False
        assert machine.snapshot.schedule is None

    async def test_the_choice_is_recorded_in_the_transcript(self) -> None:
        """A button press leaves no utterance, so the transcript needs the line."""
        machine, _sink = await at_the_schedule_question()

        await machine.choose_schedule(ScheduleKind.LATER, "20:30")

        assert any("Đón lúc 20:30" in entry.text for entry in machine.transcript)


class TestChangingTheTime:
    async def test_a_new_hour_at_the_offer_replaces_the_old_one(self) -> None:
        machine, sink = await at_the_schedule_question()
        await machine.submit_utterance("8 giờ tối")

        await machine.submit_utterance("cho tôi 9 giờ tối")

        schedule = machine.snapshot.schedule
        assert schedule is not None
        assert local_hour(schedule) == (21, 0)
        assert sink.said_matching("lúc 21:00 hôm nay")
        assert machine.snapshot.status is CallStatus.READY_TO_BOOK


class TestWhatTheOfferSays:
    """The last thing said before the customer confirms."""

    async def test_it_names_the_car_class_as_well_as_the_price(self) -> None:
        """The class is what the price depends on, so a fare without it cannot
        be checked — and a caller who is not looking at the screen chose it by
        ear several turns ago."""
        machine, sink = await at_the_schedule_question()

        await machine.choose_schedule(ScheduleKind.NOW)

        assert sink.said_matching("cho xe 4 chỗ")
        assert sink.said_matching("Cước tạm tính")

    async def test_a_scheduled_ride_names_the_car_too(self) -> None:
        machine, sink = await at_the_schedule_question()

        await machine.submit_utterance("8 giờ tối")

        assert sink.said_matching("cho xe 4 chỗ")
        assert sink.said_matching("lúc 20:00")

    async def test_changing_the_car_says_the_new_one(self) -> None:
        machine, sink = await at_the_schedule_question()
        await machine.choose_schedule(ScheduleKind.NOW)

        await machine.submit_utterance("cho tôi xe 7 chỗ")

        assert sink.said_matching("cho xe 7 chỗ")


class TestWhatIsSaidAfterBooking:
    """A car booked for tomorrow has no driver on the way."""

    async def test_an_immediate_ride_says_the_driver_is_coming(self) -> None:
        machine, sink = await at_the_schedule_question()
        await machine.choose_schedule(ScheduleKind.NOW)

        await machine.confirm_booking()

        assert sink.said_matching("Tài xế đang trên đường")

    async def test_a_scheduled_ride_says_the_hour_instead(self) -> None:
        """ "Tài xế đang trên đường tới đón" is simply untrue for 20:00 tomorrow.

        It is also the line the customer hears at the moment they stop paying
        attention, so getting it wrong is expensive.
        """
        machine, sink = await at_the_schedule_question()
        await machine.submit_utterance("8 giờ tối")

        await machine.confirm_booking()

        assert not sink.said_matching("Tài xế đang trên đường")
        assert sink.said_matching("Xe sẽ đón anh chị lúc 20:00")
        assert sink.said_matching("điều gần giờ đón")


class TestTheBooking:
    async def test_the_ride_is_created_for_the_time_the_customer_named(self) -> None:
        machine, sink = await at_the_schedule_question()
        await machine.submit_utterance("8 giờ tối")

        await machine.confirm_booking()

        assert len(sink.bookings) == 1
        booking = sink.bookings[0]
        assert booking.schedule.kind is ScheduleKind.LATER
        assert local_hour(booking.schedule) == (20, 0)

    async def test_an_immediate_ride_is_recorded_as_one(self) -> None:
        machine, sink = await at_the_schedule_question()
        await machine.choose_schedule(ScheduleKind.NOW)

        await machine.confirm_booking()

        assert sink.bookings[0].schedule.kind is ScheduleKind.NOW
        assert sink.bookings[0].schedule.at_epoch_ms is None


class TestTheClock:
    def test_the_machine_reads_the_clock_that_was_injected(self) -> None:
        """Pinned in tests, real in production — and never ``_tick``.

        ``_tick`` is a counter for ordering transcript entries. Resolving
        "8 giờ" against it would produce an instant in 1970.
        """
        machine, _sink = build()
        assert machine._now_ms() == FIXED_NOW_MS  # noqa: SLF001 - the injection is the point

    async def test_the_question_is_reachable_from_the_policy_alone(self) -> None:
        machine, _sink = await at_the_schedule_question()
        assert next_action(machine.snapshot).kind is ActionKind.ASK_SCHEDULE


class TestTheHandoffCarriesTheTime:
    async def test_an_operator_sees_a_scheduled_pickup_in_the_summary(self) -> None:
        """A ride for 20:00 is a different job from one to dispatch now.

        The operator takes over mid-call and cannot listen to the recording, so
        anything the customer already settled has to be in the summary.
        """
        machine, sink = await at_the_schedule_question()
        await machine.submit_utterance("8 giờ tối")

        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)

        assert len(sink.handoffs) == 1
        assert "hẹn đón lúc 20:00 hôm nay" in sink.handoffs[0].payload.summary

    async def test_an_immediate_ride_adds_no_line(self) -> None:
        machine, sink = await at_the_schedule_question()
        await machine.choose_schedule(ScheduleKind.NOW)

        await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)

        assert "hẹn đón" not in sink.handoffs[0].payload.summary


class TestBookingWhileTheTimeIsStillOpen:
    async def test_confirming_is_refused_until_the_time_is_settled(self) -> None:
        """Found by walking the call: "sáng mai" then the booking button.

        The customer asked to schedule and the machine had only a window, so
        taking the confirmation would have sent a car immediately for a ride
        they explicitly asked to book for the morning.
        """
        machine, sink = await at_the_schedule_question()
        await machine.submit_utterance("sáng mai")

        assert await machine.confirm_booking() is False
        assert sink.bookings == []
        assert machine.snapshot.status is not CallStatus.COMPLETED

    async def test_and_the_question_is_asked_again(self) -> None:
        machine, sink = await at_the_schedule_question()
        await machine.submit_utterance("sáng mai")
        before = len(sink.said)

        await machine.confirm_booking()

        assert len(sink.said) > before, "a refusal with no question leaves a dead line"

    async def test_it_goes_through_once_the_hour_arrives(self) -> None:
        machine, sink = await at_the_schedule_question()
        await machine.submit_utterance("sáng mai")
        await machine.submit_utterance("6 giờ")

        assert await machine.confirm_booking() is True
        assert local_hour(sink.bookings[0].schedule) == (6, 0)

    async def test_a_fare_question_can_still_book_without_being_scheduled(self) -> None:
        """US-05 route: never asked for a time, so never blocked on one."""
        machine, sink = await started()
        await machine.submit_utterance("Từ Hồ Gươm đến Times City hết bao nhiêu tiền")
        await machine.confirm_slot(SlotKind.PICKUP)
        await machine.confirm_slot(SlotKind.DESTINATION)
        await machine.choose_vehicle("sedan4")

        assert await machine.confirm_booking() is True
        assert sink.bookings[0].schedule.kind is ScheduleKind.NOW
