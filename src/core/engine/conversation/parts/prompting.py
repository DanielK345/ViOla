"""Asking the next question, quoting, and the slow-lookup filler."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable

from src.core.engine.conversation import prompts
from src.core.engine.conversation.contracts import (
    T,
)
from src.core.engine.conversation.flow import ActionKind, next_action, read_back
from src.core.engine.domain import (
    CallStatus,
    EngineError,
    HandoffReason,
    Intent,
    ScheduleKind,
    SlotKind,
)
from src.core.engine.domain.tools import (
    QuoteFareInput,
)

logger = logging.getLogger("alosm.engine")


class PromptingMixin:
    """Asking the next question, quoting, and the slow-lookup filler."""

    async def _prompt_next(self) -> None:
        action = next_action(self._snapshot)

        if action.kind is ActionKind.ASK_INTENT:
            await self._update(status=CallStatus.COLLECTING_INTENT)
            await self._say(prompts.ask_intent(self._snapshot.intent_attempts))
            return

        if action.kind is ActionKind.ASK_PICKUP:
            await self._update(status=CallStatus.COLLECTING_PICKUP)
            await self._say(prompts.ASK_PICKUP)
            return

        if action.kind is ActionKind.ASK_DESTINATION:
            await self._update(status=CallStatus.COLLECTING_DESTINATION)
            await self._say(prompts.ASK_DESTINATION)
            return

        if action.kind is ActionKind.DISAMBIGUATE and action.slot is not None:
            await self._update(
                status=(
                    CallStatus.COLLECTING_PICKUP
                    if action.slot is SlotKind.PICKUP
                    else CallStatus.COLLECTING_DESTINATION
                ),
                clarification_attempts=self._snapshot.clarification_attempts + 1,
            )
            if self._snapshot.clarification_attempts > self._config.max_address_clarifications:
                await self._escalate(HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED)
                return
            options = [c.display_address for c in self._slot(action.slot).candidates]
            await self._say(prompts.disambiguate(options, retry=self._snapshot.clarification_attempts > 1))
            return

        if action.kind is ActionKind.CONFIRM and action.slot is not None:
            selected = self._slot(action.slot).selected
            if selected is None:
                return
            await self._update(
                status=(
                    CallStatus.CONFIRMING_PICKUP
                    if action.slot is SlotKind.PICKUP
                    else CallStatus.CONFIRMING_DESTINATION
                )
            )
            await self._say(read_back(action.slot, selected))
            return

        if action.kind is ActionKind.ASK_VEHICLE:
            await self._say(prompts.ASK_VEHICLE)
            return

        if action.kind is ActionKind.ASK_SCHEDULE:
            await self._ask_schedule()
            return

        if action.kind is ActionKind.READY:
            await self._quote_and_offer()

    async def _quote_and_offer(self) -> None:
        snapshot = self._snapshot
        pickup, destination = snapshot.pickup.selected, snapshot.destination.selected
        if pickup is None or destination is None or not snapshot.vehicle_id:
            return

        await self._update(status=CallStatus.READY_TO_BOOK)
        try:
            result = await self._tools.quote_fare(
                QuoteFareInput(pickup=pickup, destination=destination, vehicle_id=snapshot.vehicle_id)
            )
        except EngineError:
            await self._update(last_error="Không lấy được giá cước.")
            # Why, then who — see ``prompts.FARE_LOOKUP_DOWN``. The customer
            # has just picked a car and is waiting for a number; a silent
            # transfer reads as AloSM having given up on them.
            await self._say(prompts.FARE_LOOKUP_DOWN)
            await self._escalate(HandoffReason.TOOL_FAILURE)
            return

        quote = result.quote
        await self._update(fare=quote)
        amount = prompts.format_vnd(quote.amount)
        if snapshot.intent is Intent.FARE_ESTIMATE:
            await self._say(prompts.fare_estimate(amount, quote.distance_km))
            return
        schedule = self._snapshot.schedule
        if schedule is not None and schedule.kind is ScheduleKind.LATER:
            await self._say(prompts.ready_to_book_scheduled(amount, schedule.display, quote.vehicle_label))
            return
        await self._say(prompts.ready_to_book(amount, quote.eta_minutes, quote.vehicle_label))

    async def _say_if_slow(self, work: Awaitable[T]) -> T:
        """Await ``work``, telling the customer if it is taking a while.

        A measured call spent 6566 ms inside address lookups, during which the
        caller heard nothing at all — against a PRD budget of 2.5 s end to end
        at p95. This does not make the lookup faster; it stops the silence,
        which is the part the customer experiences.
        """
        task = asyncio.ensure_future(work)
        done, _ = await asyncio.wait({task}, timeout=self._config.thinking_filler_seconds)
        if not done:
            await self._say(prompts.LOOKING_UP_ADDRESS, filler=True)
        return await task
