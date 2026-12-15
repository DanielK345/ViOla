"""Reading a pickup time out of what the customer said.

Deterministic on purpose. A model may propose an intent or an address text and
be re-checked, but a pickup time is a side-effect input: "8 giờ" has to mean the
same instant every time it is said, and a wrong day is a ride nobody is there
for. So this module is the only place a time is resolved, it takes the clock as
an argument rather than reading it, and every result carries a Vietnamese
read-back the customer hears before the booking is confirmed.

**Diacritics are load-bearing here.** The rest of the policy strips them, which
is right for address matching, but the words that name a time all collide with
common words once the tones are gone:

===========  ==========  ==================================================
Time word    Collides    Sentence that would be misread
===========  ==========  ==================================================
``tối``      ``tôi``     "cho tôi 8 giờ" -> 20:00 instead of 08:00
``sáng``     ``sang``    "đổi điểm đón sang Ga Hà Nội" -> a morning pickup
``ngày``     ``ngay``    "ngày mai" -> a car right now
``nay``      ``này``     "chỗ này" -> a time today
===========  ==========  ==================================================

So hours and units are matched on the stripped text ("giờ" -> "gio" is safe),
and every word that names a *day* or a *part of a day* is matched with its tones
intact. A customer whose transcript arrives without diacritics loses the
part-of-day reading, not the hour — and the read-back still says what was
understood.

Vietnam has no daylight saving, so a fixed +07:00 offset is the whole timezone
story: no tz database, and no ambiguity at a transition.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta, timezone

from src.core.engine.domain import SCHEDULE_NOW, RideSchedule, ScheduleKind

#: Indochina Time. The customer, the fleet and the operator are all in it.
VN_TZ = timezone(timedelta(hours=7))

_WHITESPACE = re.compile(r"\s+")

#: "đi luôn", "bây giờ" — an immediate ride, said the ways people say it. Tones
#: intact: "ngay" here is "ngay" (immediately), never "ngày" (day).
_NOW_PHRASES = (
    "bây giờ",
    "đi luôn",
    "đi ngay",
    "càng sớm càng tốt",
    "ngay lập tức",
    "luôn bây giờ",
)

#: Whole words meaning "now" on their own.
_NOW_WORDS = ("luôn", "ngay")

#: Which half of the day the customer named, and how a 12-hour reading moves
#: onto it. "trưa" is 11:00-13:00 in practice, so it only shifts 1 and 2.
_MORNING = ("sáng",)
_NOON = ("trưa",)
_AFTERNOON = ("chiều",)
_EVENING = ("tối", "đêm", "khuya")

#: Normalized spelling of each window, for repeating it back.
_WINDOW_LABELS = ("sáng", "trưa", "chiều", "tối", "đêm", "khuya")
_TOMORROW = "mai"
_TODAY = "nay"

#: "8 giờ", "8h", "8 giờ 30", "8h30", "20:15", and "8 rưỡi" as a second form.
_CLOCK = re.compile(r"(?:^|\s)(\d{1,2})\s*(?:gio|h|:)\s*(\d{1,2})?(?!\d)|(?:^|\s)(\d{1,2})\s*(ruoi)")

#: "15 phút nữa", "1 tiếng nữa", "2 giờ nữa" — and "nửa tiếng nữa", where both
#: "nửa" and "nữa" strip to the same "nua".
_RELATIVE_MINUTES = re.compile(r"(?:^|\s)(\d{1,3})\s*(phut|tieng|gio)\s+nua")
_RELATIVE_HALF = re.compile(r"(?:^|\s)nua\s*(?:tieng|gio)\s+nua")

#: How far ahead a spoken time may land. A customer naming a clock time means
#: today or tomorrow; anything further is a date, and this reader reads no dates.
_MAX_AHEAD = timedelta(days=2)


def _spoken(value: str) -> str:
    """Lowercased, whitespace-collapsed, **tones intact**."""
    return _WHITESPACE.sub(" ", value.lower()).strip()


def _stripped(value: str) -> str:
    """Lowercased, tones removed, **punctuation intact**.

    Deliberately not :func:`src.core.engine.domain.normalize_query`: that one mirrors the
    web client's address normalizer and drops punctuation, which turns "20:15"
    into "20 15" and leaves ``_CLOCK`` nothing to match. An address query has no
    use for a colon; a clock time is not readable without one.
    """
    decomposed = unicodedata.normalize("NFD", value.lower().replace("đ", "d"))
    without_tones = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _WHITESPACE.sub(" ", without_tones).strip()


def _has_word(text: str, word: str) -> bool:
    """Whole-word match over diacritic-bearing text.

    ``\\b`` is unreliable next to Vietnamese letters, so the boundaries are
    spelled out as "not a letter" instead.
    """
    return re.search(rf"(?<![^\W\d_]){re.escape(word)}(?![^\W\d_])", text) is not None


def _first_word(text: str, words: tuple[str, ...]) -> str | None:
    return next((word for word in words if _has_word(text, word)), None)


def _immediate() -> RideSchedule:
    return RideSchedule(kind=ScheduleKind.NOW, display=SCHEDULE_NOW)


def _display(at: datetime, now: datetime) -> str:
    """Read-back that names the day whenever it is not today.

    The day is the part a customer cannot infer and the part that goes wrong:
    "8 giờ" said at 21:00 is tomorrow morning, and they have to hear "mai".
    """
    clock = at.strftime("%H:%M")
    days = (at.date() - now.date()).days
    if days == 0:
        return f"{clock} hôm nay"
    if days == 1:
        return f"{clock} ngày mai"
    # Said in words, not "12/03": a speech engine may read the slash as a fraction or as an address.
    return f"{clock} ngày {at.day} tháng {at.month}"


def _later(at: datetime, now: datetime) -> RideSchedule | None:
    if at <= now or at - now > _MAX_AHEAD:
        return None
    return RideSchedule(
        kind=ScheduleKind.LATER,
        at_epoch_ms=int(at.timestamp() * 1000),
        display=_display(at, now),
    )


def _relative(stripped: str, now: datetime) -> RideSchedule | None:
    if _RELATIVE_HALF.search(stripped):
        return _later(now + timedelta(minutes=30), now)
    match = _RELATIVE_MINUTES.search(stripped)
    if match is None:
        return None
    amount = int(match.group(1))
    minutes = amount if match.group(2) == "phut" else amount * 60
    if minutes <= 0:
        return None
    return _later(now + timedelta(minutes=minutes), now)


def _next_word(text: str, index: int) -> str:
    rest = text[index:].split()
    return rest[0] if rest else ""


def _clock_time(stripped: str) -> tuple[int, int] | None:
    match = _CLOCK.search(stripped)
    if match is None:
        return None
    if match.group(4) == "ruoi":
        return int(match.group(3)), 30
    hour = int(match.group(1))
    if match.group(2) is not None:
        return hour, int(match.group(2))
    # "8 giờ rưỡi" — the half hour arrives as the next word.
    return hour, 30 if _next_word(stripped, match.end()) == "ruoi" else 0


def _apply_window(hour: int, window: str | None) -> int | None:
    """Move a 12-hour reading onto the part of the day that was named."""
    if window is None:
        return hour
    if window in _MORNING:
        if hour == 12:
            return 0
        return hour if hour < 12 else None
    if window in _NOON:
        if hour in (1, 2):
            return hour + 12
        return hour if hour in (11, 12) else None
    if window in _AFTERNOON or window in _EVENING:
        return hour + 12 if hour < 12 else hour
    return hour


def named_time_window(utterance: str) -> str | None:
    """The window a turn names when it names no hour: "sáng mai", "tối nay".

    Kept separate from :func:`parse_schedule`, which returns a time or nothing.
    "Sáng mai" is not a time — choosing 07:00 for it would be the machine
    deciding something the customer did not say — but it is enough to ask a
    sharper question than "em chưa nghe rõ".
    """
    spoken = _spoken(utterance)
    stripped = _stripped(utterance)
    if _CLOCK.search(stripped) or _RELATIVE_MINUTES.search(stripped):
        return None
    if _RELATIVE_HALF.search(stripped):
        return None

    window = _first_word(spoken, _WINDOW_LABELS)
    day = _first_word(spoken, (_TOMORROW, _TODAY))
    if window is None:
        return "ngày mai" if day == _TOMORROW else None
    return f"{window} {day}" if day else window


def parse_schedule(utterance: str, now_ms: int) -> RideSchedule | None:
    """What pickup time the turn names, or ``None`` if it names none.

    ``None`` is not a failure to paper over: the caller asks again rather than
    guessing, because a guess here sends a car at the wrong hour.
    """
    spoken = _spoken(utterance)
    stripped = _stripped(utterance)
    now = datetime.fromtimestamp(now_ms / 1000, VN_TZ)

    relative = _relative(stripped, now)
    if relative is not None:
        return relative

    window = _first_word(spoken, _WINDOW_LABELS)
    tomorrow = _has_word(spoken, _TOMORROW)

    clock = _clock_time(stripped)
    if clock is None:
        # A turn that names another time is never a request to leave now, even
        # when it also contains one of the "now" words.
        if window is not None or tomorrow:
            return None
        if any(phrase in spoken for phrase in _NOW_PHRASES) or _first_word(spoken, _NOW_WORDS):
            return _immediate()
        return None

    hour, minute = clock
    if minute > 59:
        return None
    shifted = _apply_window(hour, window)
    if shifted is None or shifted > 23:
        return None

    at = now.replace(hour=shifted, minute=minute, second=0, microsecond=0)
    if tomorrow:
        at += timedelta(days=1)
    elif at <= now:
        # "8 giờ" at 21:00 is tomorrow morning. The read-back says "ngày mai",
        # and the customer still has to confirm the booking after hearing it.
        at += timedelta(days=1)
    return _later(at, now)
