"""Contract tests for the Goong and GoGoDuk providers and the fail-over and cache decorators.

Ported from ViOla's contract tests (MIT, used with the ViOla team's permission) and
adapted to this repo's maps contracts. The cases that matter most are the ones where a
wrong answer would look like a right one: an outage reported as "no such address", a
relevance score the vendor never gave, or a key in an error message.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from src.backend.maps.contracts import (
    MapProviderTimeoutError,
    MapProviderUnavailableError,
    PlaceCandidate,
    RouteNotFoundError,
    RouteProviderUnavailableError,
    RouteResult,
)
from src.backend.maps.providers.composite import (
    CachingGeocodingProvider,
    FallbackGeocodingProvider,
    FallbackRoutingProvider,
    normalise,
)
from src.backend.maps.providers.gogoduk import GogodukGeocodingProvider
from src.backend.maps.providers.goong import GoongGeocodingProvider, GoongRoutingProvider
from src.backend.maps.providers.polyline import decode_polyline

POLYLINE = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"  # Google's documented example


def _client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _place(place_id: str, name: str = "Hồ Gươm", provider: str = "test") -> PlaceCandidate:
    return PlaceCandidate(
        provider_place_id=place_id,
        display_name=name,
        formatted_address=f"{name}, Hà Nội",
        latitude=21.0285,
        longitude=105.8542,
        provider=provider,
    )


def test_polyline_decodes_the_documented_example() -> None:
    assert decode_polyline(POLYLINE) == [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]


def test_a_truncated_polyline_is_a_value_error() -> None:
    with pytest.raises(ValueError):
        decode_polyline("_p~iF~ps|")


# --- Goong -------------------------------------------------------------------------------------


def goong(handler: Any) -> GoongGeocodingProvider:
    return GoongGeocodingProvider(api_key="goong-key-not-a-secret", client=_client(handler))


async def test_goong_forward_geocode_uses_the_v2_contract_and_returns_coordinates() -> None:
    seen: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "status": "OK",
                "results": [
                    {
                        "place_id": "goong-place-1",
                        "formatted_address": "91 Trung Kính, Yên Hòa, Hà Nội",
                        "geometry": {"location": {"lat": 21.01367, "lng": 105.79825}},
                    }
                ],
            },
        )

    candidates = await goong(handler).search("91 Trung Kính")

    assert seen[0].url.path == "/v2/geocode"
    assert seen[0].url.params["address"] == "91 Trung Kính"
    assert seen[0].url.params["api_key"] == "goong-key-not-a-secret"
    assert candidates[0].provider_place_id == "goong-place-1"
    assert (candidates[0].latitude, candidates[0].longitude) == (21.01367, 105.79825)
    assert candidates[0].provider == "goong"


async def test_goong_drops_a_result_without_coordinates() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"status": "OK", "results": [{"place_id": "x", "formatted_address": "Không có toạ độ"}]},
        )

    assert await goong(handler).search("không có") == []


async def test_goong_short_query_never_reaches_the_network() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("should not have been called")

    assert await goong(handler).search("a") == []


async def test_goong_zero_results_is_an_empty_list_not_an_outage() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ZERO_RESULTS", "results": []})

    assert await goong(handler).search("nơi không có thật") == []


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_goong_http_errors_are_typed_and_leak_no_key(status: int) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"status": "OVER_QUERY_LIMIT", "echo": "goong-key-not-a-secret"})

    with pytest.raises(MapProviderUnavailableError) as failure:
        await goong(handler).search("Hồ Gươm")
    assert "goong-key-not-a-secret" not in str(failure.value)


async def test_goong_timeout_is_a_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(MapProviderTimeoutError):
        await goong(handler).search("Hồ Gươm")


async def test_goong_reverse_geocode_sends_latlng() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["latlng"] == "21.0285,105.8542"
        return httpx.Response(
            200,
            json={
                "status": "OK",
                "results": [
                    {
                        "place_id": "r1",
                        "formatted_address": "Đinh Tiên Hoàng, Hà Nội",
                        "geometry": {"location": {"lat": 21.0285, "lng": 105.8542}},
                    }
                ],
            },
        )

    found = await goong(handler).reverse(21.0285, 105.8542)
    assert found is not None and found.provider_place_id == "r1"


def test_a_missing_goong_key_fails_at_construction() -> None:
    with pytest.raises(ValueError, match="GOONG_API_KEY"):
        GoongGeocodingProvider(api_key="")


def goong_router(handler: Any) -> GoongRoutingProvider:
    return GoongRoutingProvider(api_key="goong-key-not-a-secret", client=_client(handler))


async def test_goong_car_directions_decode_the_polyline_into_geojson() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v2/direction"
        assert request.url.params["vehicle"] == "car"
        assert request.url.params["origin"] == "38.5,-120.2"
        return httpx.Response(
            200,
            json={
                "status": "OK",
                "routes": [
                    {
                        "overview_polyline": {"points": POLYLINE},
                        "legs": [{"distance": {"value": 31_500}, "duration": {"value": 2_100}}],
                    }
                ],
            },
        )

    route = await goong_router(handler).route(38.5, -120.2, 43.252, -126.453)

    assert (route.distance_meters, route.duration_seconds) == (31_500, 2_100)
    assert route.provider == "goong"
    assert route.geometry == {
        "type": "LineString",
        "coordinates": [[-120.2, 38.5], [-120.95, 40.7], [-126.453, 43.252]],
    }


async def test_goong_no_route_is_not_found_and_a_bad_body_is_an_outage() -> None:
    async def none(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ZERO_RESULTS", "routes": []})

    async def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "OK", "routes": [{}]})

    with pytest.raises(RouteNotFoundError):
        await goong_router(none).route(21.0, 105.8, 21.1, 105.9)
    with pytest.raises(RouteProviderUnavailableError):
        await goong_router(broken).route(21.0, 105.8, 21.1, 105.9)


async def test_goong_route_http_failure_is_a_routing_outage() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    with pytest.raises(RouteProviderUnavailableError):
        await goong_router(handler).route(21.0, 105.8, 21.1, 105.9)


# --- GoGoDuk -----------------------------------------------------------------------------------


def prediction(index: int) -> dict[str, Any]:
    return {"placeId": f"place-{index}", "text": f"Địa chỉ số {index}", "mainText": f"Số {index}"}


def resolved(index: int) -> dict[str, Any]:
    return {
        "result": {
            "placeId": f"place-{index}",
            "name": f"Số {index}",
            "address": f"Địa chỉ số {index}, Hà Nội",
            "lat": 21.0 + index / 1000,
            "lon": 105.8 + index / 1000,
        }
    }


def gogoduk(handler: Any, *, api_key: str = "gdk_live_not_a_secret", **kwargs: Any) -> GogodukGeocodingProvider:
    return GogodukGeocodingProvider(api_key=api_key, client=_client(handler), **kwargs)


def routed(suggest: dict[str, Any], resolves: dict[str, Any], seen: list[httpx.Request] | None = None) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if request.url.path.endswith("/suggest"):
            return httpx.Response(200, json=suggest)
        return httpx.Response(200, json=resolves[request.url.params["id"]])

    return handler


async def test_gogoduk_suggest_then_resolve_becomes_a_bookable_candidate() -> None:
    seen: list[httpx.Request] = []
    candidates = await gogoduk(routed({"predictions": [prediction(1)]}, {"place-1": resolved(1)}, seen)).search(
        "địa chỉ"
    )

    assert candidates[0].provider_place_id == "place-1"
    assert candidates[0].display_name == "Địa chỉ số 1"
    assert (candidates[0].latitude, candidates[0].longitude) == (21.001, 105.801)  # vendor says "lon"
    assert all(request.headers["X-API-Key"] == "gdk_live_not_a_secret" for request in seen)
    assert seen[0].url.path.endswith("/v1/suggest") and seen[1].url.path.endswith("/v1/place/resolve")


async def test_gogoduk_resolves_at_most_five_predictions() -> None:
    suggest = {"predictions": [prediction(i) for i in range(20)]}
    resolves = {f"place-{i}": resolved(i) for i in range(20)}
    seen: list[httpx.Request] = []

    candidates = await gogoduk(routed(suggest, resolves, seen)).search("địa chỉ")

    assert len(candidates) == 5
    assert len([r for r in seen if r.url.path.endswith("/place/resolve")]) == 5


async def test_gogoduk_no_predictions_is_empty_and_short_query_skips_the_network() -> None:
    assert await gogoduk(routed({"predictions": []}, {})).search("nơi không có thật") == []

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("should not have been called")

    assert await gogoduk(handler).search("a") == []


async def test_gogoduk_one_unresolvable_place_does_not_lose_the_others() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/suggest"):
            return httpx.Response(200, json={"predictions": [prediction(1), prediction(2)]})
        if request.url.params["id"] == "place-1":
            return httpx.Response(500, json={"error": "boom"})
        return httpx.Response(200, json=resolved(2))

    assert [c.provider_place_id for c in await gogoduk(handler).search("địa chỉ")] == ["place-2"]


async def test_gogoduk_an_outage_is_raised_not_reported_as_no_such_address() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/suggest"):
            return httpx.Response(200, json={"predictions": [prediction(1), prediction(2)]})
        return httpx.Response(503, json={"error": "down"})

    with pytest.raises(MapProviderUnavailableError):
        await gogoduk(handler).search("địa chỉ")


async def test_gogoduk_a_place_without_coordinates_is_not_offered() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/suggest"):
            return httpx.Response(200, json={"predictions": [prediction(1)]})
        return httpx.Response(200, json={"result": {"placeId": "place-1", "name": "Số 1"}})

    with pytest.raises(MapProviderUnavailableError):
        await gogoduk(handler).search("địa chỉ")


async def test_gogoduk_a_rate_limit_never_leaks_its_body_or_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "limited for gdk_live_super_secret", "request_id": "req-1"})

    with pytest.raises(MapProviderUnavailableError) as failure:
        await gogoduk(handler, api_key="gdk_live_super_secret").search("Hà Nội")
    assert "gdk_live_super_secret" not in str(failure.value) and "req-1" not in str(failure.value)


async def test_gogoduk_timeout_is_a_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(MapProviderTimeoutError):
        await gogoduk(handler).search("Hà Nội")


async def test_gogoduk_requests_in_flight_are_bounded() -> None:
    peak = current = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal peak, current
        current += 1
        peak = max(peak, current)
        await asyncio.sleep(0.01)
        current -= 1
        if request.url.path.endswith("/suggest"):
            return httpx.Response(200, json={"predictions": [prediction(i) for i in range(5)]})
        return httpx.Response(200, json=resolved(int(request.url.params["id"][-1])))

    provider = gogoduk(handler, max_concurrency=3)
    await asyncio.gather(provider.search("Hồ Gươm"), provider.search("Văn Miếu"))
    assert peak <= 3


def test_gogoduk_construction_guards() -> None:
    with pytest.raises(ValueError, match="GEOCODER_API_KEY"):
        GogodukGeocodingProvider(api_key="")
    with pytest.raises(ValueError, match="max_concurrency"):
        GogodukGeocodingProvider(api_key="k", max_concurrency=0)


async def test_gogoduk_has_no_reverse_geocoding() -> None:
    assert await GogodukGeocodingProvider(api_key="k").reverse(21.0, 105.8) is None


# --- Fallback and cache ------------------------------------------------------------------------


class _Geo:
    def __init__(self, result: list[PlaceCandidate] | Exception) -> None:
        self.result = result
        self.calls = 0

    async def search(self, query: str, *, limit: int = 5) -> list[PlaceCandidate]:
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return list(self.result)

    async def reverse(self, latitude: float, longitude: float) -> PlaceCandidate | None:
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result[0] if self.result else None

    async def health_check(self) -> dict[str, Any]:
        return {"status": "ok"}


async def test_an_outage_falls_back_to_the_next_provider() -> None:
    primary, backup = _Geo(MapProviderUnavailableError("quota")), _Geo([_place("gdk-1")])
    found = await FallbackGeocodingProvider(primary, backup).search("Hồ Gươm")  # type: ignore[arg-type]
    assert found[0].provider_place_id == "gdk-1" and backup.calls == 1


async def test_a_timeout_also_falls_back() -> None:
    backup = _Geo([_place("gdk-1")])
    found = await FallbackGeocodingProvider(_Geo(MapProviderTimeoutError("slow")), backup).search("x")  # type: ignore[arg-type]
    assert found


async def test_a_valid_empty_answer_does_not_spend_the_fallbacks_quota() -> None:
    backup = _Geo([_place("never")])
    assert await FallbackGeocodingProvider(_Geo([]), backup).search("không tồn tại") == []  # type: ignore[arg-type]
    assert backup.calls == 0


async def test_fallback_ordering_in_a_three_provider_chain() -> None:
    a, b, c = _Geo(MapProviderUnavailableError("a")), _Geo(MapProviderTimeoutError("b")), _Geo([_place("c")])
    chain = FallbackGeocodingProvider(a, FallbackGeocodingProvider(b, c))  # type: ignore[arg-type]
    assert (await chain.search("x"))[0].provider_place_id == "c"


async def test_routing_falls_back_on_an_outage_but_not_on_no_route() -> None:
    class Router:
        def __init__(self, error: Exception | None) -> None:
            self.error, self.calls = error, 0

        async def route(self, *args: Any, **kwargs: Any) -> RouteResult:
            self.calls += 1
            if self.error:
                raise self.error
            return RouteResult(
                route_id="r", pickup_place_id="", destination_place_id="", distance_meters=1000, duration_seconds=60
            )

        async def health_check(self) -> dict[str, Any]:
            return {}

    backup = Router(None)
    ok = await FallbackRoutingProvider(Router(RouteProviderUnavailableError("down")), backup).route(  # type: ignore[arg-type]
        21.0, 105.8, 21.1, 105.9
    )
    assert ok.distance_meters == 1000 and backup.calls == 1

    spare = Router(None)
    with pytest.raises(RouteNotFoundError):
        await FallbackRoutingProvider(Router(RouteNotFoundError("none")), spare).route(21.0, 105.8, 21.1, 105.9)  # type: ignore[arg-type]
    assert spare.calls == 0


async def test_the_cache_answers_a_repeat_without_asking_the_provider_again() -> None:
    inner = _Geo([_place("a")])
    cache = CachingGeocodingProvider(inner, ttl_seconds=60)  # type: ignore[arg-type]
    first = await cache.search("Hồ  Gươm")
    second = await cache.search("hồ gươm")
    assert inner.calls == 1 and cache.stats() == {"hits": 1, "misses": 1, "entries": 1}
    second.clear()  # a caller trimming its list must not corrupt the next answer
    assert len(await cache.search("Hồ Gươm")) == 1 and first


async def test_the_cache_keeps_diacritics_distinct_and_remembers_empty_answers() -> None:
    assert normalise("Hồ Gươm") != normalise("Ho Guom")
    inner = _Geo([])
    cache = CachingGeocodingProvider(inner, ttl_seconds=60)  # type: ignore[arg-type]
    await cache.search("nơi không có")
    await cache.search("nơi không có")
    assert inner.calls == 1


async def test_the_cache_never_remembers_a_failure() -> None:
    inner = _Geo(MapProviderUnavailableError("blip"))
    cache = CachingGeocodingProvider(inner, ttl_seconds=60)  # type: ignore[arg-type]
    for _ in range(2):
        with pytest.raises(MapProviderUnavailableError):
            await cache.search("Hồ Gươm")
    assert inner.calls == 2 and cache.stats()["entries"] == 0


async def test_cache_entries_expire_and_the_cache_is_bounded() -> None:
    clock = [0.0]
    inner = _Geo([_place("a")])
    cache = CachingGeocodingProvider(inner, ttl_seconds=10, max_entries=2, now=lambda: clock[0])  # type: ignore[arg-type]
    await cache.search("một")
    clock[0] = 11.0
    await cache.search("một")
    assert inner.calls == 2
    await cache.search("hai")
    await cache.search("ba")
    assert cache.stats()["entries"] == 2


def test_cache_rejects_nonsense_limits() -> None:
    with pytest.raises(ValueError):
        CachingGeocodingProvider(_Geo([]), ttl_seconds=0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CachingGeocodingProvider(_Geo([]), max_entries=0)  # type: ignore[arg-type]
