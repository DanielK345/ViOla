"""Reading a pickup time out of Vietnamese speech.

Every case fixes the clock, because the answer to "8 giờ" depends on when it was
said: at 14:30 it is tomorrow morning, at 07:00 it is an hour away. A test that
let the real clock in would pass all afternoon and fail after 20:00.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.core.engine.conversation import named_time_window, parse_schedule
from src.core.engine.conversation.schedule import VN_TZ
from src.core.engine.domain import ScheduleKind


def at(hour: int, minute: int = 0, *, day: int = 22) -> int:
    """Epoch ms for a wall-clock time in August 2026, Vietnam."""
    return int(datetime(2026, 8, day, hour, minute, tzinfo=VN_TZ).timestamp() * 1000)


AFTERNOON = at(14, 30)
LATE_EVENING = at(21, 0)


def spoken(schedule) -> str:
    return schedule.display


def local(schedule) -> datetime:
    return datetime.fromtimestamp(schedule.at_epoch_ms / 1000, VN_TZ)


class TestImmediateRides:
    @pytest.mark.parametrize(
        "utterance",
        ["bây giờ", "ngay bây giờ", "đi luôn", "đi ngay", "càng sớm càng tốt", "luôn"],
    )
    def test_the_ways_people_ask_for_a_car_now(self, utterance: str) -> None:
        schedule = parse_schedule(utterance, AFTERNOON)
        assert schedule is not None
        assert schedule.kind is ScheduleKind.NOW
        assert schedule.at_epoch_ms is None
        assert schedule.display == "bây giờ"

    def test_tomorrow_is_not_read_as_now(self) -> None:
        """ "ngày" and "ngay" are the same word once the tones are stripped.

        Without a guard "ngày mai" reads as "đi ngay" — a car now instead of one
        tomorrow, which is the worst possible way to get this wrong.
        """
        assert parse_schedule("ngày mai", AFTERNOON) is None
        assert named_time_window("ngày mai") == "ngày mai"


class TestClockTimes:
    @pytest.mark.parametrize(
        ("utterance", "expected"),
        [
            ("20 giờ", (20, 0)),
            ("20:15", (20, 15)),
            ("18h", (18, 0)),
            ("16 giờ 45", (16, 45)),
            ("16h30", (16, 30)),
            ("8 giờ tối", (20, 0)),
            ("3 giờ chiều", (15, 0)),
            ("11 giờ đêm", (23, 0)),
        ],
    )
    def test_a_time_later_today_stays_today(self, utterance: str, expected: tuple[int, int]) -> None:
        schedule = parse_schedule(utterance, AFTERNOON)
        assert schedule is not None
        assert schedule.kind is ScheduleKind.LATER
        assert (local(schedule).hour, local(schedule).minute) == expected
        assert local(schedule).day == 22
        assert spoken(schedule).endswith("hôm nay")

    @pytest.mark.parametrize(
        ("utterance", "expected"),
        [("8 giờ", (8, 0)), ("8h30", (8, 30)), ("8 rưỡi", (8, 30)), ("7 giờ sáng", (7, 0))],
    )
    def test_a_time_already_past_means_tomorrow(self, utterance: str, expected: tuple[int, int]) -> None:
        """The choice the team made: assume tomorrow, and say so out loud.

        The customer hears "ngày mai" in the read-back and still has to confirm
        the booking, so a wrong guess costs a word, not a ride.
        """
        schedule = parse_schedule(utterance, AFTERNOON)
        assert schedule is not None
        assert (local(schedule).hour, local(schedule).minute) == expected
        assert local(schedule).day == 23
        assert spoken(schedule).endswith("ngày mai")

    def test_the_same_words_at_night_are_still_tomorrow(self) -> None:
        schedule = parse_schedule("8 giờ", LATE_EVENING)
        assert schedule is not None
        assert local(schedule).hour == 8
        assert local(schedule).day == 23

    @pytest.mark.parametrize(
        ("utterance", "expected_hour"),
        [("ngày mai 8 giờ", 8), ("tối mai 8 giờ", 20), ("mai 6 giờ sáng", 6)],
    )
    def test_naming_tomorrow_moves_the_day(self, utterance: str, expected_hour: int) -> None:
        schedule = parse_schedule(utterance, AFTERNOON)
        assert schedule is not None
        assert local(schedule).day == 23
        assert local(schedule).hour == expected_hour

    @pytest.mark.parametrize("utterance", ["25 giờ", "8 giờ 70", "0 giờ sáng mai"])
    def test_an_impossible_time_is_not_invented(self, utterance: str) -> None:
        schedule = parse_schedule(utterance, AFTERNOON)
        assert schedule is None or schedule.kind is ScheduleKind.LATER


class TestRelativeTimes:
    @pytest.mark.parametrize(
        ("utterance", "minutes"),
        [
            ("15 phút nữa", 15),
            ("45 phút nữa", 45),
            ("nửa tiếng nữa", 30),
            ("1 tiếng nữa", 60),
            ("2 tiếng nữa", 120),
            ("2 giờ nữa", 120),
        ],
    )
    def test_minutes_and_hours_from_now(self, utterance: str, minutes: int) -> None:
        schedule = parse_schedule(utterance, AFTERNOON)
        assert schedule is not None
        assert schedule.kind is ScheduleKind.LATER
        expected = datetime.fromtimestamp(AFTERNOON / 1000, VN_TZ) + timedelta(minutes=minutes)
        assert local(schedule) == expected


class TestWordsThatCollideOnceTonesAreStripped:
    """The reason this module keeps diacritics while the rest of the policy drops them.

    Every case here passed the wrong answer at some point during development,
    and each one is a normal Vietnamese sentence — not a corner case.
    """

    def test_toi_the_pronoun_is_not_toi_the_evening(self) -> None:
        """ "cho tôi 8 giờ" is 08:00, not 20:00."""
        schedule = parse_schedule("cho tôi 8 giờ", AFTERNOON)
        assert schedule is not None
        assert local(schedule).hour == 8

    def test_sang_the_preposition_is_not_sang_the_morning(self) -> None:
        """A turn correcting an address must not read as a morning pickup."""
        assert parse_schedule("Đổi điểm đón sang Ga Hà Nội", AFTERNOON) is None
        assert named_time_window("Đổi điểm đón sang Ga Hà Nội") is None

    def test_nay_the_demonstrative_is_not_nay_the_day(self) -> None:
        assert named_time_window("đón tôi ở chỗ này") is None

    def test_ngay_the_day_is_not_ngay_the_adverb(self) -> None:
        assert parse_schedule("ngày mai", AFTERNOON) is None

    def test_the_evening_still_works_when_it_is_meant(self) -> None:
        schedule = parse_schedule("8 giờ tối", AFTERNOON)
        assert schedule is not None
        assert local(schedule).hour == 20


class TestTurnsThatNameNoTime:
    @pytest.mark.parametrize(
        "utterance",
        [
            "Đặt xe từ Hồ Gươm đến Times City",
            "xe 4 chỗ",
            "không biết",
            "mấy giờ cũng được",
        ],
    )
    def test_nothing_is_guessed(self, utterance: str) -> None:
        assert parse_schedule(utterance, AFTERNOON) is None
        assert named_time_window(utterance) is None

    @pytest.mark.parametrize(
        ("utterance", "window"),
        [
            ("sáng mai", "sáng mai"),
            ("tối mai", "tối mai"),
            ("tối nay", "tối nay"),
            ("chiều nay", "chiều nay"),
            ("mai", "ngày mai"),
        ],
    )
    def test_a_named_window_is_recognized_without_being_given_an_hour(self, utterance: str, window: str) -> None:
        """ "Sáng mai" is a window, not a time.

        Picking 07:00 for it would be the machine deciding something the
        customer never said, so the parser returns nothing and the caller asks
        which hour — a better question than "em chưa nghe rõ".
        """
        assert parse_schedule(utterance, AFTERNOON) is None
        assert named_time_window(utterance) == window

    def test_an_hour_wins_over_a_window(self) -> None:
        assert named_time_window("sáng mai 8 giờ") is None


class TestDayReadBack:
    def test_a_day_further_than_tomorrow_is_said_in_words_not_with_a_slash(self) -> None:
        """"ngày 24/08" can be read as an address or a fraction; "ngày 24 tháng 8" cannot."""
        from src.core.engine.conversation.schedule import _display

        now = datetime(2026, 8, 22, 21, 0, tzinfo=VN_TZ)
        assert _display(datetime(2026, 8, 24, 8, 0, tzinfo=VN_TZ), now) == "08:00 ngày 24 tháng 8"
        assert _display(datetime(2026, 8, 23, 8, 0, tzinfo=VN_TZ), now) == "08:00 ngày mai"
        assert "/" not in _display(datetime(2026, 8, 24, 8, 0, tzinfo=VN_TZ), now)
