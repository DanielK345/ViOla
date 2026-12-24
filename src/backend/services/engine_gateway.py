"""Durable side of the engine's tools: persist places and quotes, create bookings, hand off.

``EngineTools`` measures routes and prices fares. This gateway makes them real: it
persists the places the customer picked, issues a signed quote from the measured
route, and creates the booking through the same ``BookingService`` the legacy path uses,
so idempotency, quote verification and the audit trail are unchanged.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from src.backend.services.booking_service import BookingService
from src.backend.services.engine_tools import VEHICLE_LABELS, RouteMeasurement
from src.backend.services.maps_service import MapsService
from src.backend.services.quote_service import QuoteService
from src.core.engine.domain import (
    AddressCandidate,
    AuthUser,
    BookedBy,
    Booking,
    BookingNotAllowed,
    BookingStatus,
    EngineError,
    ErrorCode,
    FareQuote,
    QueueEntry,
    QueueStatus,
    booking_blockers,
)
from src.core.engine.domain.tools import (
    CreateBookingInput,
    CreateBookingOutput,
    QuoteFareInput,
    RequestHandoffInput,
    RequestHandoffOutput,
)

logger = logging.getLogger(__name__)

_ACTIVE_HANDOFF = {"pending", "accepted", "connected"}


class _Resolved(Protocol):
    place_id: str
    serviceable: bool | None


@dataclass(frozen=True)
class IssuedQuote:
    quote_id: str
    pickup_place_id: str
    destination_place_id: str
    vehicle_id: str
    fare: FareQuote

    def to_json(self) -> dict[str, object]:
        return {
            "quote_id": self.quote_id,
            "pickup_place_id": self.pickup_place_id,
            "destination_place_id": self.destination_place_id,
            "vehicle_id": self.vehicle_id,
            "fare": self.fare.model_dump(mode="json"),
        }

    @classmethod
    def from_json(cls, raw: dict[str, object]) -> IssuedQuote:
        return cls(
            quote_id=str(raw["quote_id"]),
            pickup_place_id=str(raw["pickup_place_id"]),
            destination_place_id=str(raw["destination_place_id"]),
            vehicle_id=str(raw["vehicle_id"]),
            fare=FareQuote.model_validate(raw["fare"]),
        )


def _split_candidate_id(candidate: AddressCandidate) -> tuple[str, str]:
    provider, _, provider_place_id = candidate.id.partition(":")
    return (provider, provider_place_id) if provider_place_id else ("engine", candidate.id)


class DurableEngineGateway:
    """Per-call adapter. One instance serves one voice session."""

    def __init__(
        self,
        *,
        session_id: str,
        user_id: str,
        maps: MapsService,
        quotes: QuoteService,
        bookings: BookingService,
        create_handoff: Callable[[str], Awaitable[str]],
        now_ms: Callable[[], int] = lambda: int(time.time() * 1000),
        issued: dict[tuple[str, str, str], IssuedQuote] | None = None,
    ) -> None:
        self._session_id = session_id
        self._user_id = user_id
        self._maps = maps
        self._quotes = quotes
        self._bookings = bookings
        self._create_handoff = create_handoff
        self._now_ms = now_ms
        # Shared with the caller so a transport that rebuilds the gateway each request (REST)
        # can keep the quotes it issued; the voice worker keeps one gateway per call.
        self._issued = issued if issued is not None else {}

    async def _resolve(self, candidate: AddressCandidate) -> _Resolved:
        provider, provider_place_id = _split_candidate_id(candidate)
        place = await self._maps.resolve_place(
            provider=provider,
            provider_place_id=provider_place_id,
            session_id=self._session_id,
            candidate_data={
                "display_name": candidate.display_address,
                "formatted_address": candidate.display_address,
                "latitude": candidate.lat,
                "longitude": candidate.lng,
                "types": [],
            },
        )
        if place.serviceable is False:
            raise EngineError(ErrorCode.INVALID_INPUT, "Địa chỉ này nằm ngoài khu vực phục vụ của ViOla.")
        return place

    async def on_quote(self, payload: QuoteFareInput, fare: FareQuote, route: RouteMeasurement) -> None:
        """Persist the places and a signed quote for the route that was just measured."""
        try:
            pickup = await self._resolve(payload.pickup)
            destination = await self._resolve(payload.destination)
            stored = await self._quotes.issue_quote(
                user_id=self._user_id,
                session_id=self._session_id,
                pickup_place_id=pickup.place_id,
                destination_place_id=destination.place_id,
                vehicle_type=payload.vehicle_id,
                route_distance_km=route.distance_km,
                route_duration_minutes=route.duration_minutes,
                route_provider=route.provider,
            )
        except EngineError:
            raise
        except Exception as exc:
            logger.exception("engine quote could not be persisted session=%s", self._session_id)
            raise EngineError(ErrorCode.UNAVAILABLE, "Chưa lưu được báo giá, vui lòng thử lại.") from exc
        quote_id = str(stored.get("quote_id") or stored["estimate_id"])
        key = (payload.pickup.id, payload.destination.id, payload.vehicle_id)
        self._issued[key] = IssuedQuote(quote_id, pickup.place_id, destination.place_id, payload.vehicle_id, fare)

    async def create_booking(
        self,
        payload: CreateBookingInput,
        *,
        actor: AuthUser,
        client_idempotency_key: str | None = None,
    ) -> CreateBookingOutput:
        blockers = booking_blockers(payload.pickup, payload.destination)
        if blockers:
            raise BookingNotAllowed(blockers)
        pickup, destination = payload.pickup.selected, payload.destination.selected
        assert pickup is not None and destination is not None
        issued = self._issued.get((pickup.id, destination.id, payload.vehicle_id))
        if issued is None:
            raise EngineError(ErrorCode.CONFLICT, "Báo giá không còn hiệu lực, tôi sẽ báo lại giá cho bạn.")
        try:
            result = await self._bookings.create_booking_from_quote(
                {
                    "quote_id": issued.quote_id,
                    "fare_estimate_id": issued.quote_id,
                    "idempotency_key": f"{self._session_id}:create_booking:{issued.quote_id}",
                    "session_id": self._session_id,
                    "user_id": self._user_id,
                    "pickup_place_id": issued.pickup_place_id,
                    "destination_place_id": issued.destination_place_id,
                    "vehicle_type": issued.vehicle_id,
                    "pickup": pickup.model_dump(mode="json"),
                    "destination": destination.model_dump(mode="json"),
                    # ViOla's nullable schedule means NOW for old/immediate
                    # bookings. Persist only explicit future pickup times.
                    "schedule": (
                        payload.schedule.model_dump(mode="json", by_alias=True)
                        if payload.schedule is not None and payload.schedule.kind.value == "LATER"
                        else None
                    ),
                }
            )
        except Exception as exc:
            logger.exception("engine booking failed session=%s", self._session_id)
            raise EngineError(ErrorCode.UNAVAILABLE, "Chưa tạo được chuyến xe, vui lòng thử lại.") from exc
        booking = Booking(
            id=str(result["booking_id"]),
            call_id=payload.call_id,
            customer_phone_masked=payload.customer_phone_masked,
            customer_id=actor.id,
            pickup=pickup,
            destination=destination,
            vehicle_label=VEHICLE_LABELS.get(payload.vehicle_id, payload.vehicle_id),
            fare=issued.fare,
            schedule=payload.schedule or _immediate(),
            status=BookingStatus.CONFIRMED,
            booked_by=BookedBy.AI,
            created_at=self._now_ms(),
        )
        return CreateBookingOutput(booking=booking, deduplicated=False)

    async def request_handoff(self, payload: RequestHandoffInput) -> RequestHandoffOutput:
        raw = await self._create_handoff(f"{payload.payload.reason.value}: {payload.payload.summary}")
        try:
            record = json.loads(raw)
        except json.JSONDecodeError:
            record = {}
        if str(record.get("status") or "") not in _ACTIVE_HANDOFF:
            raise EngineError(ErrorCode.UNAVAILABLE, "Chưa chuyển được cho tổng đài viên.")
        entry = QueueEntry(
            id=str(record.get("handoff_id") or f"handoff:{payload.payload.call_id}"),
            call_id=payload.payload.call_id,
            status=QueueStatus.WAITING,
            payload=payload.payload,
            enqueued_at=self._now_ms(),
        )
        return RequestHandoffOutput(entry=entry)


def _immediate():  # type: ignore[no-untyped-def]
    from src.core.engine.domain import SCHEDULE_NOW, RideSchedule, ScheduleKind

    return RideSchedule(kind=ScheduleKind.NOW, display=SCHEDULE_NOW)
