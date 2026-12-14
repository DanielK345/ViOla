"""Questions asked in the middle of a booking: price, arrival time, which cars.

None of them is an answer to what the agent last asked, so none changes the
booking. Each is answered, then the question that was on the table is asked
again — exactly as it was said, so "nhắc lại" and a second interruption both
land on the same sentence.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from src.core.engine.conversation import prompts
from src.core.engine.conversation.extraction import Extraction
from src.core.engine.domain import EngineError, Intent, ScheduleKind, VehicleOption
from src.core.engine.domain.tools import QuoteFareInput
from src.core.nlu.question import QuestionKind, detect_question
from src.core.nlu.vehicle_match import detect_unsupported_vehicle

logger = logging.getLogger("alosm.engine")


class QuestionsMixin:
    """Answer a question without letting it change the booking."""

    async def _answer_question(self, utterance: str, reading: Extraction, vehicles: Sequence[VehicleOption]) -> bool:
        """True when the turn was a question and has been answered."""
        kind = detect_question(utterance)
        if kind is None or self._snapshot.intent is Intent.UNKNOWN:
            return False
        # "Từ A đến B, giá bao nhiêu" is a booking that mentions its price.
        if reading.pickup_text or reading.destination_text:
            return False
        pending = self._last_said
        offered = [vehicle.label[:1].lower() + vehicle.label[1:] for vehicle in vehicles]

        # "Có xe 16 chỗ không?" has an honest answer — no — and the "có" in it
        # must not reach the read-back as a yes, which is where a fall-through
        # would land. Said here, once, with what there is instead.
        missing = (
            detect_unsupported_vehicle(utterance, vehicles)
            if kind is QuestionKind.AVAILABILITY and reading.vehicle_id is None
            else None
        )

        if missing is not None:
            await self._say(prompts.vehicle_unsupported(missing, offered, ask=False))
        elif kind is QuestionKind.MENU:
            await self._say(prompts.vehicle_menu(offered))
        elif kind is QuestionKind.AVAILABILITY:
            chosen = next((v for v in vehicles if v.id == reading.vehicle_id), None)
            await self._say(prompts.vehicle_available(chosen.label) if chosen else prompts.vehicle_menu(offered))
        elif kind is QuestionKind.ETA:
            await self._say(self._arrival_answer())
        else:
            await self._say(await self._price_answer(reading, vehicles))

        # The answer overwrote ``_last_said``; the question is what "nhắc lại"
        # must repeat, so put it back before asking it again.
        self._last_said = pending
        await self._repeat_last_question()
        return True

    def _arrival_answer(self) -> str:
        schedule = self._snapshot.schedule
        if schedule is not None and schedule.kind is ScheduleKind.LATER:
            return prompts.eta_scheduled(schedule.display)
        if self._snapshot.fare is not None:
            return prompts.eta_now(self._snapshot.fare.eta_minutes)
        return prompts.ETA_UNKNOWN

    async def _price_answer(self, reading: Extraction, vehicles: Sequence[VehicleOption]) -> str:
        """What the named car — or the chosen one, or each car — would cost.

        Quoted, never set: asking what a 7-seater costs is not choosing one.
        """
        pickup, destination = self._snapshot.pickup.selected, self._snapshot.destination.selected
        if pickup is None or destination is None:
            return prompts.PRICE_NEEDS_ROUTE

        wanted = reading.vehicle_id or self._snapshot.vehicle_id
        targets = [v for v in vehicles if v.id == wanted] if wanted else list(vehicles)
        quotes: list[tuple[str, str]] = []
        for vehicle in targets:
            try:
                result = await self._tools.quote_fare(
                    QuoteFareInput(pickup=pickup, destination=destination, vehicle_id=vehicle.id)
                )
            except EngineError:
                logger.warning("engine.price_question_failed")
                return prompts.PRICE_UNAVAILABLE
            quotes.append((result.quote.vehicle_label, prompts.format_vnd(result.quote.amount)))
        return prompts.fare_for_vehicles(quotes) if quotes else prompts.PRICE_UNAVAILABLE
