"""Operator-recorded bookings and the customer's confirmation."""

from __future__ import annotations

import logging

from src.core.engine.conversation import prompts
from src.core.engine.conversation.flow import ActionKind, next_action
from src.core.engine.domain import (
    AddressSlot,
    Booking,
    CallStatus,
    EngineError,
    TranscriptRole,
    booking_blockers,
)
from src.core.engine.domain.tools import (
    CreateBookingInput,
)

logger = logging.getLogger("alosm.engine")


class BookingMixin:
    """Operator-recorded bookings and the customer's confirmation."""

    async def record_operator_booking(self, booking: Booking) -> bool:
        """The operator booked this call from the takeover screen.

        The customer is still on the line — the MVP bridges no audio to the
        operator, so from the caller's side nothing has visibly happened since
        "vui lòng giữ máy". This publishes the ride the same way an agent
        booking does, so the customer's screen shows the confirmation and the
        trip exactly as it would have, and the transcript records who booked it.

        The addresses come from the booking, not from the snapshot: the agent
        handed off *because* it could not resolve one of them, so the snapshot
        holds the ambiguous version and the operator's ticket holds the real
        one. Same for the car and the fare.

        Returns False when there is nothing to publish — no handoff in flight,
        or a ride already recorded — so a repeated queue event is harmless.
        """
        async with self._lock:
            if self._snapshot.status is CallStatus.COMPLETED:
                return False
            if not self._handed_off:
                # A ride the agent itself created goes through
                # ``_confirm_booking``; this path is only for the operator's.
                return False
            await self._update(
                status=CallStatus.COMPLETED,
                trip_reference=booking.id,
                pickup=AddressSlot(candidates=[booking.pickup], selected=booking.pickup, confirmed=True),
                destination=AddressSlot(
                    candidates=[booking.destination],
                    selected=booking.destination,
                    confirmed=True,
                ),
                vehicle_id=booking.fare.vehicle_id,
                fare=booking.fare,
                schedule=booking.schedule,
            )
            await self._append(TranscriptRole.SYSTEM, prompts.booking_created(booking.id))
            await self._say(prompts.handoff_booked(booking.schedule))
            await self._sink.booked(booking)
            return True

    async def confirm_booking(self) -> bool:
        async with self._lock:
            return await self._confirm_booking()

    async def _confirm_booking(self) -> bool:
        """Creates a booking while the caller already owns ``self._lock``."""
        if not self._accepting_commands:
            return False
        snapshot = self._snapshot
        if booking_blockers(snapshot.pickup, snapshot.destination) or not snapshot.vehicle_id:
            # The tool would refuse anyway; refusing here keeps the customer
            # from hearing "đang xử lý" for something that cannot happen.
            return False

        if next_action(snapshot).kind is ActionKind.ASK_SCHEDULE:
            # The customer said "sáng mai" and then pressed the booking button.
            # Taking it would send a car now for a ride they asked to schedule,
            # so the command is refused and the question asked again. A fare
            # question that ends in a booking never lands here: it is never
            # asked for a pickup time in the first place.
            await self._prompt_next()
            return False

        await self._update(status=CallStatus.EXECUTING_TOOL, last_error=None)
        try:
            result = await self._tools.create_booking(
                CreateBookingInput(
                    call_id=snapshot.call_id,
                    customer_phone_masked=snapshot.customer_phone_masked,
                    pickup=snapshot.pickup,
                    destination=snapshot.destination,
                    vehicle_id=snapshot.vehicle_id,
                    schedule=snapshot.schedule,
                ),
                actor=self._actor,
            )
        except EngineError as error:
            await self._update(status=CallStatus.READY_TO_BOOK, last_error=error.message)
            await self._say(prompts.BOOKING_BUSY)
            return True

        booking = result.booking
        await self._update(status=CallStatus.COMPLETED, trip_reference=booking.id)
        await self._append(TranscriptRole.SYSTEM, prompts.booking_created(booking.id))
        await self._say(prompts.booking_done(booking.schedule))
        await self._sink.booked(booking)
        return True
