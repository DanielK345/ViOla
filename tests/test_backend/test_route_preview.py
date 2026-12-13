from __future__ import annotations

import pytest

from src.backend.api.routes import maps as maps_routes
from src.backend.maps.contracts import RouteNotFoundError, RouteProviderUnavailableError, RouteResult
from src.backend.maps.providers.base import RoutingProvider
from src.backend.maps.service_area import ServiceAreaChecker, ServiceAreaResult
from src.backend.services.route_preview_service import Point, RoutePreviewError, RoutePreviewService

PICKUP = Point(21.0285, 105.8542)
DEST = Point(21.0074, 105.8231)
LINE = {"type": "LineString", "coordinates": [[105.8542, 21.0285], [105.8231, 21.0074]]}


class FakeRouter(RoutingProvider):
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple[float, float, float, float]] = []

    async def route(self, pickup_lat, pickup_lon, dest_lat, dest_lon, *, profile="driving"):
        self.calls.append((pickup_lat, pickup_lon, dest_lat, dest_lon))
        if self.error:
            raise self.error
        return RouteResult(
            route_id="r1",
            pickup_place_id="",
            destination_place_id="",
            distance_meters=5200.0,
            duration_seconds=900.0,
            geometry=LINE,
            provider="fake",
        )

    async def health_check(self):
        return {"status": "ok"}


class OutsideArea(ServiceAreaChecker):
    def check(self, latitude, longitude):
        return ServiceAreaResult(serviceable=False, service_area_id=None, reason="OUTSIDE_SERVICE_AREA")


async def test_preview_returns_geometry_without_any_price():
    router = FakeRouter()
    body = await RoutePreviewService(router).preview(PICKUP, DEST)

    assert body == {"geometry": LINE, "distance_meters": 5200.0, "duration_seconds": 900.0, "provider": "fake"}
    assert router.calls == [(21.0285, 105.8542, 21.0074, 105.8231)]
    assert not {"fare", "amount", "price", "quote"} & set(body)


@pytest.mark.parametrize("bad", [Point(91, 0), Point(0, 181), Point(-91, 0), Point(0, -181)])
async def test_preview_rejects_impossible_coordinates_before_routing(bad):
    router = FakeRouter()
    with pytest.raises(RoutePreviewError) as caught:
        await RoutePreviewService(router).preview(bad, DEST)
    assert caught.value.code == "INVALID_COORDINATES"
    assert caught.value.status == 422
    assert router.calls == []


async def test_preview_rejects_points_outside_service_area():
    router = FakeRouter()
    with pytest.raises(RoutePreviewError) as caught:
        await RoutePreviewService(router, OutsideArea()).preview(PICKUP, DEST)
    assert caught.value.code == "OUT_OF_SERVICE_AREA"
    assert router.calls == []


async def test_preview_maps_provider_failures():
    with pytest.raises(RoutePreviewError) as no_route:
        await RoutePreviewService(FakeRouter(error=RouteNotFoundError())).preview(PICKUP, DEST)
    assert (no_route.value.code, no_route.value.status) == ("ROUTE_NOT_FOUND", 422)

    with pytest.raises(RoutePreviewError) as down:
        await RoutePreviewService(FakeRouter(error=RouteProviderUnavailableError())).preview(PICKUP, DEST)
    assert (down.value.code, down.value.status) == ("ROUTING_UNAVAILABLE", 503)


async def test_preview_endpoint_requires_session_access_and_returns_geometry(client, monkeypatch):
    seen: list[str] = []

    async def allow(session_id, authorization):
        seen.append(session_id)

    monkeypatch.setattr(maps_routes, "_require_session_access", allow)
    monkeypatch.setattr(maps_routes, "_route_preview", RoutePreviewService(FakeRouter()))

    response = await client.post(
        "/api/v1/routes/preview",
        json={
            "session_id": "ses_1",
            "pickup": {"lat": PICKUP.lat, "lng": PICKUP.lng},
            "destination": {"lat": DEST.lat, "lng": DEST.lng},
        },
    )

    assert response.status_code == 200
    assert response.json()["geometry"] == LINE
    assert seen == ["ses_1"]


async def test_preview_endpoint_reports_bad_coordinates_as_422(client, monkeypatch):
    async def allow(session_id, authorization):
        return None

    monkeypatch.setattr(maps_routes, "_require_session_access", allow)
    monkeypatch.setattr(maps_routes, "_route_preview", RoutePreviewService(FakeRouter()))

    response = await client.post(
        "/api/v1/routes/preview",
        json={"session_id": "ses_1", "pickup": {"lat": 120, "lng": 0}, "destination": {"lat": 0, "lng": 0}},
    )

    assert response.status_code == 422
    assert response.json()["detail"]["error"] == "INVALID_COORDINATES"
