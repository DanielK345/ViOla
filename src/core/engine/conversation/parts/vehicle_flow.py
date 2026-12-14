"""Vehicle questions, changes and choice."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from src.core.engine.conversation import prompts
from src.core.engine.conversation.extraction import Extraction
from src.core.engine.conversation.flow import ActionKind, next_action
from src.core.engine.domain import (
    CallStatus,
    Intent,
    TranscriptRole,
    VehicleOption,
)
from src.core.nlu.vehicle_match import detect_unsupported_vehicle

logger = logging.getLogger("alosm.engine")


class VehicleMixin:
    """Vehicle questions, changes and choice."""

    async def _reject_unsupported_vehicle(
        self,
        utterance: str,
        reading: Extraction,
        vehicles: Sequence[VehicleOption],
    ) -> bool:
        """Says so when the customer asks for a car the menu does not carry.

        Returns True when the turn was consumed. A turn that also names an
        address is *not* consumed — the notice is spoken, then the address is
        read back as usual — so one unsupported word never costs the customer a
        route they had already given.
        """
        if reading.vehicle_id or not vehicles:
            return False
        asking = next_action(self._snapshot).kind is ActionKind.ASK_VEHICLE
        requested = detect_unsupported_vehicle(utterance, vehicles, awaiting_vehicle=asking)
        if requested is None:
            return False

        carries_route = bool(reading.pickup_text or reading.destination_text)
        offered = [vehicle.label[:1].lower() + vehicle.label[1:] for vehicle in vehicles]
        await self._say(prompts.vehicle_unsupported(requested, offered, ask=asking and not carries_route))
        if carries_route:
            return False
        if not asking:
            await self._prompt_next()
        return True

    async def _answer_vehicle_question(self, reading: Extraction) -> bool:
        """Applies a vehicle choice when a vehicle choice is what was asked for.

        Returns True when the turn was consumed as that answer.

        Without this, "xe 4 chỗ" went on to `_fill_slots` like any other turn.
        An extractor that reads an address out of it — and one did — has its
        result written straight over the destination, because `_fill_slots`
        replaces the slot with a bare `AddressSlot(raw=...)`. The customer had
        explicitly confirmed that address; the machine asked them a question,
        got its answer, and threw away the answer to the previous one.

        Deliberately narrow: only when the machine is waiting for a vehicle and
        the turn names one. A turn naming both a vehicle and an address earlier
        in the call still fills slots as before.
        """
        if self._snapshot.vehicle_id is not None or not reading.vehicle_id:
            return False
        if next_action(self._snapshot).kind is not ActionKind.ASK_VEHICLE:
            return False
        await self._update(vehicle_id=reading.vehicle_id)
        await self._prompt_next()
        return True

    async def _change_vehicle(self, reading: Extraction) -> bool:
        """A different car, named after one was already chosen.

        Nothing is settled until the booking is confirmed, so the customer may
        change the car at any point up to it — including while the offer is on
        the table. The fare depends on the car, so that case is re-quoted rather
        than merely re-said.

        Narrow on purpose. Only a turn that names a car reaches here, and not
        while the machine is the one asking — :meth:`_answer_vehicle_question`
        owns that turn — nor before the intent is known, where answering the
        question actually asked still comes first. A turn naming a car *and* an
        address applies the car but is not consumed, so the address still
        reaches ``_fill_slots``.
        """
        chosen = reading.vehicle_id
        if not chosen or chosen == self._snapshot.vehicle_id:
            return False
        if self._snapshot.intent is Intent.UNKNOWN:
            return False
        if next_action(self._snapshot).kind is ActionKind.ASK_VEHICLE:
            return False

        await self._update(vehicle_id=chosen)
        if reading.pickup_text or reading.destination_text:
            return False
        if self._snapshot.status is CallStatus.READY_TO_BOOK:
            await self._quote_and_offer()
        else:
            await self._prompt_next()
        return True

    async def choose_vehicle(self, vehicle_id: str) -> bool:
        async with self._lock:
            if not self._accepting_commands:
                return False
            vehicles = (await self._tools.list_vehicles()).vehicles
            chosen = next((v for v in vehicles if v.id == vehicle_id), None)
            if chosen is None:
                # An id that is not in the catalogue is a client bug, not a
                # customer choice. The ack reports it as unapplied so the UI can
                # re-ask instead of waiting for a turn that will never come.
                return False
            await self._update(vehicle_id=vehicle_id)
            await self._append(TranscriptRole.CUSTOMER, prompts.chose_vehicle(chosen.label))
            await self._prompt_next()
            return True
