"""The pickup-time question, its answers and changes."""

from __future__ import annotations

import logging

from src.core.engine.conversation import prompts
from src.core.engine.conversation.contracts import (
    _MAX_SCHEDULE_ASKS,
    _immediately,
)
from src.core.engine.conversation.extraction import Extraction
from src.core.engine.conversation.flow import ActionKind, next_action
from src.core.engine.conversation.schedule import named_time_window, parse_schedule
from src.core.engine.domain import (
    CallStatus,
    Intent,
    ScheduleKind,
    TranscriptRole,
)

logger = logging.getLogger("alosm.engine")


class ScheduleMixin:
    """The pickup-time question, its answers and changes."""

    async def _ask_schedule(self) -> None:
        """Asks when the customer wants the car, varying the wording each time.

        Asking one sentence three times is what makes an agent sound like a
        recording, and it is also useless: a caller who did not parse "hẹn giờ
        đón" will not parse it repeated. After ``_MAX_SCHEDULE_ASKS`` the ride
        falls back to an immediate one, said out loud — the customer still has
        the booking confirmation to refuse, and a call cannot sit on this
        question forever.
        """
        asked = self._snapshot.schedule_attempts
        if asked >= _MAX_SCHEDULE_ASKS:
            await self._update(schedule=_immediately())
            await self._say(prompts.schedule_defaulted_to_now())
            await self._quote_and_offer()
            return

        await self._update(status=CallStatus.COLLECTING_SCHEDULE, schedule_attempts=asked + 1)
        if asked == 0:
            await self._say(prompts.ASK_SCHEDULE)
            return
        await self._say(prompts.schedule_not_understood(asked - 1))

    async def _answer_schedule_question(self, utterance: str) -> bool:
        """Reads a pickup time when a pickup time is what was asked for.

        Narrow for the same reason :meth:`_answer_vehicle_question` is: "8 giờ"
        must not reach ``_fill_slots``, where an extractor that reads an address
        out of it overwrites one the customer already confirmed.

        A turn naming no time at all is *not* consumed. At this point the
        customer may be correcting an address instead of answering, and
        swallowing that would cost them the correction; falling through re-asks
        the question anyway.
        """
        if self._snapshot.schedule is not None:
            return False
        if next_action(self._snapshot).kind is not ActionKind.ASK_SCHEDULE:
            return False

        schedule = parse_schedule(utterance, self._now_ms())
        if schedule is not None:
            await self._update(schedule=schedule)
            await self._prompt_next()
            return True

        # "Sáng mai" is a window, not a time. Asking for the hour is a better
        # question than "em chưa nghe rõ", and choosing 07:00 for them would be
        # the machine deciding something the customer never said.
        window = named_time_window(utterance)
        if window is None:
            return False

        await self._update(schedule_attempts=self._snapshot.schedule_attempts + 1)
        if self._snapshot.schedule_attempts > _MAX_SCHEDULE_ASKS:
            await self._update(schedule=_immediately())
            await self._say(prompts.schedule_defaulted_to_now())
            await self._quote_and_offer()
            return True
        await self._say(prompts.ask_schedule_hour(window))
        return True

    async def _change_schedule(self, utterance: str, reading: Extraction) -> bool:
        """A pickup time named at any point before the confirmation.

        Said early — while an address is still being read back — it used to be
        dropped, and the customer was asked for it again two questions later.

        A turn that also names an address is left alone entirely: a normalized
        address can carry something clock-shaped ("số 8H Trần Hưng Đạo" strips
        to "so 8h ..."), and reading an hour out of that would send a car at a
        time nobody said. Losing a time the machine is going to ask for anyway
        is the cheaper mistake.
        """
        if self._snapshot.intent is Intent.UNKNOWN:
            return False
        if next_action(self._snapshot).kind is ActionKind.ASK_SCHEDULE:
            # :meth:`_answer_schedule_question` owns the turn, and it also
            # handles "sáng mai", which is a window rather than a time.
            return False
        if reading.pickup_text or reading.destination_text:
            return False

        schedule = parse_schedule(utterance, self._now_ms())
        if schedule is None or schedule == self._snapshot.schedule:
            return False
        await self._update(schedule=schedule)
        if self._snapshot.status is CallStatus.READY_TO_BOOK:
            # The fare does not depend on the hour, so the offer is simply made
            # again rather than re-priced.
            await self._quote_and_offer()
        else:
            await self._prompt_next()
        return True

    async def choose_schedule(self, kind: ScheduleKind, text: str | None = None) -> bool:
        """Applies "đặt ngay" or "hẹn giờ" from the call screen.

        The client sends what the customer picked and, for a scheduled ride, the
        text they typed — never an instant. Resolving "20:30" against a clock is
        a derived value, and the rule that keeps a normalized address on the
        server keeps the pickup instant here too.
        """
        async with self._lock:
            if not self._accepting_commands:
                return False
            if kind is ScheduleKind.NOW:
                schedule = _immediately()
            else:
                parsed = parse_schedule(text or "", self._now_ms())
                if parsed is None or parsed.kind is not ScheduleKind.LATER:
                    # Unreadable, or a time already past. Reported as unapplied
                    # so the UI can say so, rather than booking an hour nobody
                    # meant.
                    return False
                schedule = parsed
            await self._update(schedule=schedule)
            await self._append(TranscriptRole.CUSTOMER, prompts.chose_schedule(schedule.display))
            await self._prompt_next()
            return True
