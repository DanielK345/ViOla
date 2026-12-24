"""Offline fakes for the ported conversation engine tests.

Adapted from ViOla's ``viola_providers.fakes`` and ``viola_api.tools.ToolRegistry``
(MIT, used with the ViOla team's permission). The machine only talks to the
``ConversationTools`` protocol; ``FakeTools`` implements it with in-memory
providers so every test runs with no network and no database.
"""

from __future__ import annotations

import asyncio
import math
import secrets
import time
from types import SimpleNamespace

from src.core.engine.domain import (
    SCHEDULE_NOW,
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
    RideSchedule,
    ScheduleKind,
    UserRole,
    VehicleOption,
    booking_blockers,
    booking_idempotency_key,
)
from src.core.engine.domain.tools import (
    CreateBookingInput,
    CreateBookingOutput,
    ListVehiclesOutput,
    QuoteFareInput,
    QuoteFareOutput,
    RequestHandoffInput,
    RequestHandoffOutput,
    SearchAddressInput,
    SearchAddressOutput,
)
from tests.test_core.engine.geocode_fixtures import lookup_address


def _now_ms() -> int:
    return int(time.time() * 1000)


# ── Geocoder ────────────────────────────────────────────────────────────────


class FakeGeocoder:
    name = "fake"

    def __init__(self, *, search_delay_seconds: float = 0.0) -> None:
        #: Public so a test can hold the machine inside a tool call. A real
        #: lookup is not instant — ADR 0003 measured 5.7 s against GoGoDuk — and
        #: "the customer speaks again while the machine is still working" is
        #: unreachable with a geocoder that answers before the next line runs.
        self.search_delay_seconds = search_delay_seconds

    async def search(self, query: str) -> list[AddressCandidate]:
        if self.search_delay_seconds:
            await asyncio.sleep(self.search_delay_seconds)
        return lookup_address(query)


# ── Fare ────────────────────────────────────────────────────────────────────

VEHICLES: tuple[VehicleOption, ...] = (
    VehicleOption(id="sedan4", label="Xe 4 chỗ", seats=4, base_fare=15_000, per_km=11_500),
    VehicleOption(id="suv7", label="Xe 7 chỗ", seats=7, base_fare=20_000, per_km=14_500),
    VehicleOption(id="eco4", label="Xe tiết kiệm 4 chỗ", seats=4, base_fare=12_000, per_km=9_500),
)


def distance_km(a: AddressCandidate, b: AddressCandidate) -> float:
    """Haversine distance in km — enough for a plausible offline fare."""
    radius = 6371.0
    d_lat = math.radians(b.lat - a.lat)
    d_lng = math.radians(b.lng - a.lng)
    lat1 = math.radians(a.lat)
    lat2 = math.radians(b.lat)
    h = math.sin(d_lat / 2) ** 2 + math.sin(d_lng / 2) ** 2 * math.cos(lat1) * math.cos(lat2)
    return 2 * radius * math.asin(math.sqrt(h))


def _quote(pickup: AddressCandidate, destination: AddressCandidate, vehicle: VehicleOption):
    km = max(1.2, distance_km(pickup, destination))
    return FareQuote(
        vehicle_id=vehicle.id,
        vehicle_label=vehicle.label,
        currency="VND",
        amount=round((vehicle.base_fare + km * vehicle.per_km) / 1000) * 1000,
        distance_km=round(km * 10) / 10,
        eta_minutes=max(3, round(km * 2.6)),
    )


class FakeFareProvider:
    name = "fake"

    async def list_vehicles(self) -> list[VehicleOption]:
        return [vehicle.model_copy() for vehicle in VEHICLES]

    async def quote(
        self,
        pickup: AddressCandidate,
        destination: AddressCandidate,
        vehicle_id: str,
    ) -> FareQuote:
        vehicle = next((v for v in VEHICLES if v.id == vehicle_id), None)
        if vehicle is None:
            raise EngineError(ErrorCode.INVALID_INPUT, "Loại xe không hợp lệ.")
        return _quote(pickup, destination, vehicle)


# ── Booking ─────────────────────────────────────────────────────────────────


class FakeBookingProvider:
    """In-memory ride store with real idempotency.

    The idempotency behaviour is not a fake detail — it is the invariant a
    retry must not violate (``AGENTS.md``), so it is implemented and tested
    here and re-tested against whatever replaces this in CP7.
    """

    name = "fake"

    def __init__(self) -> None:
        self._by_key: dict[str, Booking] = {}
        self._order: list[str] = []
        self._lock = asyncio.Lock()

    async def create(
        self,
        *,
        idempotency_key: str,
        call_id: str,
        customer_phone_masked: str,
        pickup: AddressCandidate,
        destination: AddressCandidate,
        vehicle_id: str,
        booked_by: str,
        schedule: RideSchedule | None = None,
        customer_id: str | None = None,
        driver_id: str | None = None,
    ) -> tuple[Booking, bool]:
        vehicle = next((v for v in VEHICLES if v.id == vehicle_id), None)
        if vehicle is None:
            raise EngineError(ErrorCode.INVALID_INPUT, "Loại xe không hợp lệ.")

        async with self._lock:
            existing = self._by_key.get(idempotency_key)
            if existing is not None:
                return existing, True

            booking = Booking(
                id=idempotency_key,
                call_id=call_id,
                customer_phone_masked=customer_phone_masked,
                customer_id=customer_id,
                driver_id=driver_id,
                pickup=pickup,
                destination=destination,
                vehicle_label=vehicle.label,
                fare=_quote(pickup, destination, vehicle),
                schedule=schedule or RideSchedule(kind=ScheduleKind.NOW, display=SCHEDULE_NOW),
                status=BookingStatus.CONFIRMED,
                booked_by=BookedBy(booked_by),
                created_at=_now_ms(),
            )
            self._by_key[idempotency_key] = booking
            self._order.insert(0, idempotency_key)
            return booking, False

    async def list_by_customer(self, customer_phone_masked: str) -> list[Booking]:
        return [
            self._by_key[key] for key in self._order if self._by_key[key].customer_phone_masked == customer_phone_masked
        ]

    async def list_by_customer_id(self, customer_id: str) -> list[Booking]:
        return [self._by_key[key] for key in self._order if self._by_key[key].customer_id == customer_id]


# ── Speech to text ──────────────────────────────────────────────────────────

# ── Queue, hub and tools ────────────────────────────────────────────────────


class FakeQueue:
    def __init__(self) -> None:
        self.entries: list[QueueEntry] = []

    async def enqueue(self, payload):  # noqa: ANN001, ANN201
        entry = QueueEntry(
            id=f"HO-{secrets.token_hex(3).upper()}",
            call_id=payload.call_id,
            status=QueueStatus.WAITING,
            payload=payload,
            enqueued_at=_now_ms(),
        )
        self.entries.insert(0, entry)
        return entry


class FakeHub:
    """Counts the consoles that are open, which is all the machine asks."""

    def __init__(self) -> None:
        self._operators: set[str] = set()

    def subscribe(self, *, operator_id: str) -> None:
        self._operators.add(operator_id)

    @property
    def operators_available(self) -> int:
        return len(self._operators)


class FakeTools:
    """``ConversationTools`` over in-memory providers (ViOla's ``ToolRegistry`` minus I/O)."""

    def __init__(self, providers: SimpleNamespace, queue: FakeQueue, hub: FakeHub | None = None) -> None:
        self._providers = providers
        self._queue = queue
        self._hub = hub

    def operators_available(self) -> int | None:
        return None if self._hub is None else self._hub.operators_available

    async def search_address(self, payload: SearchAddressInput) -> SearchAddressOutput:
        return SearchAddressOutput(candidates=await self._providers.geocoder.search(payload.query))

    async def list_vehicles(self) -> ListVehiclesOutput:
        return ListVehiclesOutput(vehicles=await self._providers.fare.list_vehicles())

    async def quote_fare(self, payload: QuoteFareInput) -> QuoteFareOutput:
        quote = await self._providers.fare.quote(payload.pickup, payload.destination, payload.vehicle_id)
        return QuoteFareOutput(quote=quote)

    async def create_booking(
        self,
        payload: CreateBookingInput,
        *,
        actor: AuthUser,
        client_idempotency_key: str | None = None,
    ) -> CreateBookingOutput:
        if actor.role is not UserRole.OPERATOR and actor.phone != payload.customer_phone_masked:
            raise EngineError(ErrorCode.UNAUTHORIZED, "Cuộc gọi không thuộc tài khoản này.")
        customer_id = actor.id if actor.role is UserRole.CUSTOMER else payload.customer_id
        if not customer_id:
            raise EngineError(ErrorCode.INVALID_INPUT, "Cuộc gọi này chưa có danh tính khách hàng nên chưa đặt được xe.")
        blockers = booking_blockers(payload.pickup, payload.destination)
        if blockers:
            raise BookingNotAllowed(blockers)
        pickup, destination = payload.pickup.selected, payload.destination.selected
        assert pickup is not None and destination is not None
        key = booking_idempotency_key(payload.call_id, payload.pickup, payload.destination, payload.vehicle_id)
        booking, deduplicated = await self._providers.booking.create(
            idempotency_key=key,
            call_id=payload.call_id,
            customer_phone_masked=payload.customer_phone_masked,
            customer_id=customer_id,
            driver_id=payload.driver_id,
            pickup=pickup,
            destination=destination,
            vehicle_id=payload.vehicle_id,
            booked_by=payload.booked_by.value,
            schedule=payload.schedule,
        )
        return CreateBookingOutput(booking=booking, deduplicated=deduplicated)

    async def request_handoff(self, payload: RequestHandoffInput) -> RequestHandoffOutput:
        return RequestHandoffOutput(entry=await self._queue.enqueue(payload.payload))


def build_providers() -> SimpleNamespace:
    return SimpleNamespace(geocoder=FakeGeocoder(), fare=FakeFareProvider(), booking=FakeBookingProvider())
