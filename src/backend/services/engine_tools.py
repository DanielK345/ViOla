"""Adapter from the conversation engine's tool contract to ViOla's map and pricing services.

The engine (``src/core/engine``) only talks to ``ConversationTools``. This class answers
the three read-only tools with real coordinates:

* ``search_address`` — gazetteer alias first (what the customer *meant*), then the
  configured geocoder chain (where it *is*);
* ``list_vehicles`` — the ViOla catalog, labelled so the engine's vehicle detection works;
* ``quote_fare`` — measured route distance from the routing chain, priced by the
  catalog. There is no demo estimate here: if no router can measure the trip, the
  tool fails and the engine says so instead of quoting a number nobody measured.

``create_booking`` and ``request_handoff`` touch durable state and are injected, so the
wiring lives with the worker (Phase 2.2) and this module stays free of I/O it does not own.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import NamedTuple

from src.backend.maps.contracts import (
    MapProviderTimeoutError,
    MapProviderUnavailableError,
    PlaceCandidate,
    RouteNotFoundError,
    RouteProviderUnavailableError,
)
from src.backend.maps.providers.base import GeocodingProvider, RoutingProvider
from src.backend.services.place_search_service import canonical_place_name
from src.backend.services.pricing_service import PricingService
from src.core.engine.domain import (
    AddressCandidate,
    AuthUser,
    EngineError,
    ErrorCode,
    FareQuote,
    VehicleOption,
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

logger = logging.getLogger(__name__)

# Labels the engine's vehicle detection understands: "xe 4 chỗ" is the plain 4-seater,
# the premium car is reached by naming it, and seat counts break ties.
VEHICLE_LABELS: dict[str, str] = {
    "MOTORBIKE": "Xe máy",
    "CAR_4": "Xe 4 chỗ",
    "CAR_7": "Xe 7 chỗ",
    "LUXURY": "Xe cao cấp",
}
_COUNTRY_SUFFIXES = {"việt nam", "vietnam", "viet nam"}
_MAX_CANDIDATES = 5

CreateBooking = Callable[..., Awaitable[CreateBookingOutput]]
# Called after a fare is priced, with the measured route, so a durable gateway can persist
# and sign it. Raising EngineError there means "no quote".
QuoteIssued = Callable[[QuoteFareInput, FareQuote, "RouteMeasurement"], Awaitable[None]]
RequestHandoff = Callable[[RequestHandoffInput], Awaitable[RequestHandoffOutput]]


def _city_of(formatted_address: str) -> str:
    parts = [part.strip() for part in formatted_address.split(",") if part.strip()]
    while parts and parts[-1].lower() in _COUNTRY_SUFFIXES:
        parts.pop()
    return parts[-1] if parts else ""


def to_engine_candidate(place: PlaceCandidate) -> AddressCandidate:
    return AddressCandidate(
        id=f"{place.provider}:{place.provider_place_id}",
        display_address=place.formatted_address or place.display_name,
        city=_city_of(place.formatted_address),
        lat=place.latitude,
        lng=place.longitude,
        # No provider documents a relevance score; list position would be invented.
        confidence=None,
    )


class RouteMeasurement(NamedTuple):
    distance_km: float
    duration_minutes: int
    provider: str


class EngineTools:
    """``ConversationTools`` over ViOla's geocoding, routing and pricing."""

    def __init__(
        self,
        *,
        geocoder: GeocodingProvider,
        router: RoutingProvider,
        pricing: PricingService | None = None,
        create_booking: CreateBooking | None = None,
        request_handoff: RequestHandoff | None = None,
        on_quote: QuoteIssued | None = None,
        operators_available: Callable[[], int | None] = lambda: None,
        alias: Callable[[str], str | None] = canonical_place_name,
    ) -> None:
        self._geocoder = geocoder
        self._router = router
        self._pricing = pricing or PricingService()
        self._create_booking = create_booking
        self._request_handoff = request_handoff
        self._on_quote = on_quote
        self._operators_available = operators_available
        self._alias = alias

    def operators_available(self) -> int | None:
        return self._operators_available()

    # -- read-only tools ---------------------------------------------------------------

    async def search_address(self, payload: SearchAddressInput) -> SearchAddressOutput:
        query = payload.query
        canonical = self._alias(query)
        if canonical:
            # The gazetteer knows the Hanoi seed set; anchoring on the city keeps the
            # geocoder from drifting to a namesake elsewhere.
            query = canonical if "hà nội" in canonical.lower() else f"{canonical}, Hà Nội"
        try:
            found = await self._geocoder.search(query, limit=_MAX_CANDIDATES)
        except MapProviderTimeoutError as exc:
            raise EngineError(ErrorCode.PROVIDER_TIMEOUT, "Dịch vụ tìm địa chỉ phản hồi quá chậm.") from exc
        except MapProviderUnavailableError as exc:
            raise EngineError(ErrorCode.UNAVAILABLE, "Dịch vụ tìm địa chỉ đang không phản hồi.") from exc
        return SearchAddressOutput(candidates=[to_engine_candidate(place) for place in found])

    async def list_vehicles(self) -> ListVehiclesOutput:
        vehicles = [
            VehicleOption(
                id=vehicle_type,
                label=VEHICLE_LABELS.get(vehicle_type, vehicle.display_name),
                seats=vehicle.capacity,
                base_fare=vehicle.base_fare,
                per_km=vehicle.tiers[0].per_km,
            )
            for vehicle_type, vehicle in self._pricing.catalog.vehicles.items()
        ]
        return ListVehiclesOutput(vehicles=vehicles)

    async def quote_fare(self, payload: QuoteFareInput) -> QuoteFareOutput:
        vehicle_id = payload.vehicle_id
        if vehicle_id not in self._pricing.catalog.vehicles:
            raise EngineError(ErrorCode.INVALID_INPUT, "Loại xe không hợp lệ.")
        pickup, destination = payload.pickup, payload.destination
        try:
            route = await self._router.route(pickup.lat, pickup.lng, destination.lat, destination.lng)
        except RouteNotFoundError as exc:
            raise EngineError(ErrorCode.NOT_FOUND, "Chưa tìm được đường đi giữa hai địa chỉ này.") from exc
        except (RouteProviderUnavailableError, MapProviderUnavailableError, MapProviderTimeoutError) as exc:
            raise EngineError(ErrorCode.UNAVAILABLE, "Dịch vụ tính quãng đường đang không phản hồi.") from exc
        distance_km = route.distance_meters / 1000
        if distance_km <= 0:
            raise EngineError(ErrorCode.NOT_FOUND, "Chưa tìm được đường đi giữa hai địa chỉ này.")
        priced = self._pricing.estimate_fare_for_route(
            pickup_place_id=pickup.id,
            destination_place_id=destination.id,
            vehicle_type=vehicle_id,
            distance_km=distance_km,
            duration_minutes=max(1, round(route.duration_seconds / 60)),
        )
        fare = FareQuote(
            vehicle_id=vehicle_id,
            vehicle_label=VEHICLE_LABELS.get(vehicle_id, vehicle_id),
            currency="VND",
            amount=int(priced["fare_amount"]),  # type: ignore[call-overload]
            distance_km=float(priced["distance_km"]),  # type: ignore[arg-type]
            eta_minutes=int(priced["eta_minutes"]),  # type: ignore[call-overload]
        )
        if self._on_quote is not None:
            measurement = RouteMeasurement(distance_km, max(1, round(route.duration_seconds / 60)), route.provider)
            await self._on_quote(payload, fare, measurement)
        return QuoteFareOutput(quote=fare)

    # -- side-effecting tools: injected, owned by the worker --------------------------------

    async def create_booking(
        self,
        payload: CreateBookingInput,
        *,
        actor: AuthUser,
        client_idempotency_key: str | None = None,
    ) -> CreateBookingOutput:
        if self._create_booking is None:
            raise EngineError(ErrorCode.UNAVAILABLE, "Chưa kết nối được dịch vụ đặt xe.")
        return await self._create_booking(payload, actor=actor, client_idempotency_key=client_idempotency_key)

    async def request_handoff(self, payload: RequestHandoffInput) -> RequestHandoffOutput:
        if self._request_handoff is None:
            raise EngineError(ErrorCode.UNAVAILABLE, "Chưa kết nối được hàng chờ tổng đài viên.")
        return await self._request_handoff(payload)
