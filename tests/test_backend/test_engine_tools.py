"""EngineTools: the conversation engine running on AloSM's geocoder, router and catalog."""

from __future__ import annotations

from typing import Any

import pytest

from src.backend.maps.contracts import (
    MapProviderTimeoutError,
    MapProviderUnavailableError,
    PlaceCandidate,
    RouteNotFoundError,
    RouteProviderUnavailableError,
    RouteResult,
)
from src.backend.services.engine_tools import VEHICLE_LABELS, EngineTools, to_engine_candidate
from src.core.engine.conversation import ConversationConfig, ConversationMachine
from src.core.engine.conversation.prompts import ADDRESS_LOOKUP_DOWN, FARE_LOOKUP_DOWN
from src.core.engine.domain import (
    BookedBy,
    Booking,
    BookingNotAllowed,
    BookingStatus,
    CallStatus,
    EngineError,
    ErrorCode,
    ScheduleKind,
    SlotKind,
    booking_blockers,
    booking_idempotency_key,
)
from src.core.engine.domain.tools import (
    CreateBookingInput,
    CreateBookingOutput,
    QuoteFareInput,
    RequestHandoffInput,
    SearchAddressInput,
)
from src.core.engine.snapshot_bridge import is_current_fingerprint, snapshot_from_call
from tests.test_core.engine.support import FakeQueue, FakeTools, build_providers
from tests.test_core.engine.test_machine import CUSTOMER, FIXED_NOW_MS, RecordingSink

PLACES = {
    "hồ gươm": ("hg-1", "Hồ Gươm, Hoàn Kiếm, Hà Nội, Việt Nam", 21.0285, 105.8542),
    "times city": ("tc-1", "Times City, Hai Bà Trưng, Hà Nội, Việt Nam", 20.9954, 105.8674),
}


def _place(key: str, provider: str = "fake") -> PlaceCandidate:
    place_id, address, lat, lng = PLACES[key]
    return PlaceCandidate(
        provider_place_id=place_id,
        display_name=address.split(",")[0],
        formatted_address=address,
        latitude=lat,
        longitude=lng,
        provider=provider,
    )


class FakeGeocoder:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.queries: list[str] = []

    async def search(self, query: str, *, limit: int = 5) -> list[PlaceCandidate]:
        self.queries.append(query)
        if self.error:
            raise self.error
        return [_place(key) for key in PLACES if key in query.lower()][:limit]

    async def reverse(self, latitude: float, longitude: float) -> PlaceCandidate | None:
        return None

    async def health_check(self) -> dict[str, Any]:
        return {}


class FakeRouter:
    def __init__(self, distance_m: float = 8_460, error: Exception | None = None) -> None:
        self.distance_m, self.error, self.calls = distance_m, error, 0

    async def route(self, *args: Any, **kwargs: Any) -> RouteResult:
        self.calls += 1
        if self.error:
            raise self.error
        return RouteResult(
            route_id="r",
            pickup_place_id="",
            destination_place_id="",
            distance_meters=self.distance_m,
            duration_seconds=1_140,
        )

    async def health_check(self) -> dict[str, Any]:
        return {}


def _booking_stand_in(tools_ref: list[EngineTools]) -> Any:
    """Stands in for the durable booking service the worker injects in Phase 2.2."""

    async def create(payload: CreateBookingInput, *, actor: Any, client_idempotency_key: str | None = None) -> Any:
        blockers = booking_blockers(payload.pickup, payload.destination)
        if blockers:
            raise BookingNotAllowed(blockers)
        pickup, destination = payload.pickup.selected, payload.destination.selected
        assert pickup and destination
        fare = (
            await tools_ref[0].quote_fare(
                QuoteFareInput(pickup=pickup, destination=destination, vehicle_id=payload.vehicle_id)
            )
        ).quote
        return CreateBookingOutput(
            booking=Booking(
                id=booking_idempotency_key(payload.call_id, payload.pickup, payload.destination, payload.vehicle_id),
                call_id=payload.call_id,
                customer_phone_masked=payload.customer_phone_masked,
                customer_id=actor.id,
                pickup=pickup,
                destination=destination,
                vehicle_label=VEHICLE_LABELS[payload.vehicle_id],
                fare=fare,
                status=BookingStatus.CONFIRMED,
                booked_by=BookedBy.AI,
                created_at=FIXED_NOW_MS,
            ),
            deduplicated=False,
        )

    return create


def _tools(
    geocoder: FakeGeocoder | None = None, router: FakeRouter | None = None, *, alias: Any = lambda q: None, **kw: Any
) -> EngineTools:
    legacy = FakeTools(build_providers(), FakeQueue())
    ref: list[EngineTools] = []
    tools = EngineTools(
        geocoder=geocoder or FakeGeocoder(),  # type: ignore[arg-type]
        router=router or FakeRouter(),  # type: ignore[arg-type]
        create_booking=_booking_stand_in(ref),
        request_handoff=legacy.request_handoff,
        alias=alias,
        **kw,
    )
    ref.append(tools)
    return tools


async def _machine(tools: EngineTools) -> tuple[ConversationMachine, RecordingSink]:
    sink = RecordingSink()
    machine = ConversationMachine(
        call_id="CA-ENGINE-TOOLS",
        actor=CUSTOMER,
        tools=tools,  # type: ignore[arg-type]
        sink=sink,
        config=ConversationConfig(),
        started_at=1_770_000_000_000,
        now_ms=lambda: FIXED_NOW_MS,
    )
    await machine.start()
    return machine, sink


async def _until_quoted(machine: ConversationMachine) -> None:
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    await machine.confirm_slot(SlotKind.PICKUP)
    await machine.confirm_slot(SlotKind.DESTINATION)
    await machine.submit_utterance("xe 4 chỗ")
    await machine.submit_utterance("đi luôn")


async def test_a_full_booking_runs_on_geocoded_places_and_a_measured_route() -> None:
    router = FakeRouter(8_460)
    machine, sink = await _machine(_tools(router=router))

    await _until_quoted(machine)
    call = machine.snapshot
    assert call.status is CallStatus.READY_TO_BOOK and call.fare is not None
    assert call.pickup.selected is not None and call.pickup.selected.lat == 21.0285
    assert call.fare.distance_km == 8.5 and call.fare.eta_minutes == 19
    assert router.calls == 1

    await machine.submit_utterance("Xác nhận.")
    assert machine.snapshot.status is CallStatus.COMPLETED and len(sink.bookings) == 1


async def test_a_different_route_gives_a_different_quote_and_fingerprint() -> None:
    quotes = []
    for distance in (8_460, 14_000):
        machine, _ = await _machine(_tools(router=FakeRouter(distance)))
        await _until_quoted(machine)
        quotes.append(snapshot_from_call(machine.snapshot, session_id="s").quote)

    short, long = quotes
    assert short is not None and long is not None
    assert short.amount < long.amount
    assert short.fingerprint != long.fingerprint and short.quote_id == long.quote_id


async def test_a_router_outage_means_no_quote_rather_than_an_invented_one() -> None:
    machine, sink = await _machine(_tools(router=FakeRouter(error=RouteProviderUnavailableError("down"))))
    await _until_quoted(machine)

    assert machine.snapshot.fare is None
    assert sink.said_matching(FARE_LOOKUP_DOWN)


async def test_a_geocoder_outage_is_said_out_loud() -> None:
    machine, sink = await _machine(_tools(geocoder=FakeGeocoder(MapProviderUnavailableError("down"))))
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    assert sink.said_matching(ADDRESS_LOOKUP_DOWN)
    assert machine.snapshot.pickup.selected is None


async def test_search_address_translates_provider_errors() -> None:
    with pytest.raises(EngineError) as timeout:
        await _tools(geocoder=FakeGeocoder(MapProviderTimeoutError("slow"))).search_address(
            SearchAddressInput(query="Hồ Gươm")
        )
    assert timeout.value.code is ErrorCode.PROVIDER_TIMEOUT
    with pytest.raises(EngineError) as down:
        await _tools(geocoder=FakeGeocoder(MapProviderUnavailableError("x"))).search_address(
            SearchAddressInput(query="Hồ Gươm")
        )
    assert down.value.code is ErrorCode.UNAVAILABLE


async def test_the_gazetteer_alias_rewrites_the_query_and_anchors_it_on_hanoi() -> None:
    geocoder = FakeGeocoder()
    tools = _tools(geocoder=geocoder, alias=lambda q: "Hồ Gươm" if q == "ho guom" else None)

    await tools.search_address(SearchAddressInput(query="ho guom"))
    await tools.search_address(SearchAddressInput(query="Times City"))

    assert geocoder.queries == ["Hồ Gươm, Hà Nội", "Times City"]  # unknown words reach the geocoder untouched


async def test_candidates_carry_provider_prefixed_ids_city_and_no_invented_score() -> None:
    output = await _tools().search_address(SearchAddressInput(query="Hồ Gươm"))
    candidate = output.candidates[0]
    assert candidate.id == "fake:hg-1" and candidate.city == "Hà Nội" and candidate.confidence is None
    assert to_engine_candidate(_place("times city", "goong")).id == "goong:tc-1"


async def test_the_vehicle_list_matches_the_catalog_and_the_engine_can_read_the_labels() -> None:
    from src.core.engine.conversation import detect_vehicle

    vehicles = (await _tools().list_vehicles()).vehicles
    assert {v.id for v in vehicles} == set(VEHICLE_LABELS)
    assert detect_vehicle("xe 4 chỗ", vehicles) == "CAR_4"
    assert detect_vehicle("xe 7 chỗ", vehicles) == "CAR_7"
    assert detect_vehicle("xe cao cấp", vehicles) == "LUXURY"
    assert detect_vehicle("xe máy", vehicles) == "MOTORBIKE"


async def test_quote_fare_rejects_an_unknown_vehicle_and_a_missing_route() -> None:
    tools = _tools()
    pickup = to_engine_candidate(_place("hồ gươm"))
    destination = to_engine_candidate(_place("times city"))
    with pytest.raises(EngineError) as bad:
        await tools.quote_fare(QuoteFareInput(pickup=pickup, destination=destination, vehicle_id="SPACESHIP"))
    assert bad.value.code is ErrorCode.INVALID_INPUT

    lost = _tools(router=FakeRouter(error=RouteNotFoundError("none")))
    with pytest.raises(EngineError) as no_route:
        await lost.quote_fare(QuoteFareInput(pickup=pickup, destination=destination, vehicle_id="CAR_4"))
    assert no_route.value.code is ErrorCode.NOT_FOUND


async def test_side_effect_tools_fail_closed_when_nothing_is_wired() -> None:
    tools = EngineTools(geocoder=FakeGeocoder(), router=FakeRouter())  # type: ignore[arg-type]
    with pytest.raises(EngineError):
        await tools.create_booking(None, actor=CUSTOMER)  # type: ignore[arg-type]
    with pytest.raises(EngineError):
        await tools.request_handoff(None)  # type: ignore[arg-type]
    assert tools.operators_available() is None
    assert CreateBookingInput and RequestHandoffInput  # contracts stay importable from here


async def test_an_old_fingerprint_is_refused_after_the_route_changes() -> None:
    machine, _ = await _machine(_tools(router=FakeRouter(8_460)))
    await _until_quoted(machine)
    call = machine.snapshot
    seen = snapshot_from_call(call, session_id="s").quote
    assert seen is not None and call.fare is not None
    assert is_current_fingerprint(call, seen.fingerprint)

    # Same addresses and vehicle, longer route: a new quote, so the old confirmation is stale.
    longer = call.model_copy(update={"fare": call.fare.model_copy(update={"distance_km": 15.0})})
    assert not is_current_fingerprint(longer, seen.fingerprint)
    repriced = call.model_copy(update={"fare": call.fare.model_copy(update={"amount": call.fare.amount + 1000})})
    assert not is_current_fingerprint(repriced, seen.fingerprint)


async def test_an_old_fingerprint_is_refused_after_the_pickup_time_changes() -> None:
    machine, _ = await _machine(_tools())
    await _until_quoted(machine)
    now = machine.snapshot
    seen = snapshot_from_call(now, session_id="s").quote
    assert seen is not None and is_current_fingerprint(now, seen.fingerprint)

    later = now.model_copy(
        update={
            "schedule": now.schedule.model_copy(
                update={"kind": ScheduleKind.LATER, "at_epoch_ms": FIXED_NOW_MS + 3_600_000, "display": "15:30 hôm nay"}
            )
        }
    )
    assert not is_current_fingerprint(later, seen.fingerprint)
    assert is_current_fingerprint(later, snapshot_from_call(later, session_id="s").quote.fingerprint)  # type: ignore[union-attr]


def test_a_call_without_a_quote_has_no_current_fingerprint() -> None:
    from src.core.engine.domain import CallSnapshot

    call = CallSnapshot(call_id="c", customer_phone_masked="0901***567", started_at=1)
    assert not is_current_fingerprint(call, "anything")
