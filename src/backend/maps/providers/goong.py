"""Goong V2 geocoding and driving directions.

Ported from ViOla (MIT, used with the ViOla team's permission). Contract:
https://help.goong.io/kb/rest-api-v2/geocode-rest-api-v2/geocode-v2/ and
https://help.goong.io/kb/rest-api-v2/directions-rest-api-v2/directions-v2/

The API key stays on the backend and the worker. It is never sent to the browser.
Licence and quota for production are not yet granted (ViOla ADR 0003); keep a
fallback provider behind it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx

from src.backend.maps.contracts import (
    InvalidRouteInputError,
    MapProviderUnavailableError,
    PlaceCandidate,
    RouteNotFoundError,
    RouteProviderUnavailableError,
    RouteResult,
    TrafficDataStatus,
    validate_latitude,
    validate_longitude,
)
from src.backend.maps.providers.base import GeocodingProvider, RoutingProvider
from src.backend.maps.providers.http import get_json
from src.backend.maps.providers.polyline import decode_polyline, to_geojson_linestring

DEFAULT_BASE_URL = "https://rsapi.goong.io"
_MAX_CANDIDATES = 20


def _place_from_result(item: dict[str, Any]) -> PlaceCandidate | None:
    try:
        location = item["geometry"]["location"]
        lat = validate_latitude(float(location["lat"]))
        lng = validate_longitude(float(location["lng"]))
        place_id = str(item["place_id"])
        address = str(item["formatted_address"])
    except (KeyError, TypeError, ValueError):
        return None
    if not place_id or not address:
        return None
    return PlaceCandidate(
        provider_place_id=place_id,
        display_name=str(item.get("name") or address),
        formatted_address=address,
        latitude=lat,
        longitude=lng,
        types=[str(t) for t in item.get("types", []) if t],
        provider="goong",
        provider_payload_version="v2",
    )


class _GoongBase:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "",
        timeout: float = 6.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("GOONG_API_KEY is not configured")
        self._api_key = api_key
        self._base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._timeout = timeout
        self._client = client

    async def _get(self, path: str, params: dict[str, str]) -> Any:
        return await get_json(
            provider="goong",
            base_url=self._base_url,
            path=path,
            params={**params, "api_key": self._api_key},
            headers=None,
            timeout=self._timeout,
            client=self._client,
        )

    @staticmethod
    def _health() -> dict[str, Any]:
        # A real probe would spend quota on every poll; report configuration honestly.
        return {"provider": "goong", "status": "configured", "checked": False}


class GoongGeocodingProvider(_GoongBase, GeocodingProvider):
    async def search(self, query: str, *, limit: int = 5) -> list[PlaceCandidate]:
        cleaned = query.strip()
        if len(cleaned) < 2:
            return []
        body = await self._get("/v2/geocode", {"address": cleaned})
        if not isinstance(body, dict) or body.get("status", "OK") not in {"OK", "ZERO_RESULTS"}:
            raise MapProviderUnavailableError("goong geocode status not OK")
        results = body.get("results", [])
        if not isinstance(results, list):
            raise MapProviderUnavailableError("goong returned malformed geocode data")
        candidates = [c for c in (_place_from_result(r) for r in results if isinstance(r, dict)) if c]
        return candidates[: min(limit, _MAX_CANDIDATES)]

    async def reverse(self, latitude: float, longitude: float) -> PlaceCandidate | None:
        lat = validate_latitude(latitude)
        lng = validate_longitude(longitude)
        body = await self._get("/v2/geocode", {"latlng": f"{lat},{lng}"})
        if not isinstance(body, dict) or body.get("status", "OK") not in {"OK", "ZERO_RESULTS"}:
            raise MapProviderUnavailableError("goong reverse status not OK")
        for item in body.get("results", []) if isinstance(body.get("results"), list) else []:
            candidate = _place_from_result(item) if isinstance(item, dict) else None
            if candidate:
                return candidate
        return None

    async def health_check(self) -> dict[str, Any]:
        return self._health()


class GoongRoutingProvider(_GoongBase, RoutingProvider):
    async def route(
        self,
        pickup_lat: float,
        pickup_lon: float,
        dest_lat: float,
        dest_lon: float,
        *,
        profile: str = "driving",
    ) -> RouteResult:
        p_lat, p_lon = validate_latitude(pickup_lat), validate_longitude(pickup_lon)
        d_lat, d_lon = validate_latitude(dest_lat), validate_longitude(dest_lon)
        try:
            body = await self._get(
                "/v2/direction",
                {"origin": f"{p_lat},{p_lon}", "destination": f"{d_lat},{d_lon}", "vehicle": "car"},
            )
        except MapProviderUnavailableError as exc:
            raise RouteProviderUnavailableError(str(exc)) from exc
        if not isinstance(body, dict):
            raise RouteProviderUnavailableError("goong returned malformed direction data")
        status = str(body.get("status", "OK"))
        if status in {"ZERO_RESULTS", "NOT_FOUND"}:
            raise RouteNotFoundError(f"goong: {status}")
        if status == "INVALID_REQUEST":
            raise InvalidRouteInputError("goong: INVALID_REQUEST")
        if status != "OK":
            raise RouteProviderUnavailableError(f"goong status {status}")
        try:
            route = body["routes"][0]
            leg = route["legs"][0]
            points = decode_polyline(route["overview_polyline"]["points"])
            if len(points) < 2:
                raise ValueError("missing geometry")
            distance = float(leg["distance"]["value"])
            duration = float(leg["duration"]["value"])
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RouteProviderUnavailableError("goong returned malformed route data") from exc
        return RouteResult(
            route_id=f"rte_{uuid4().hex[:16]}",
            pickup_place_id="",
            destination_place_id="",
            distance_meters=distance,
            duration_seconds=duration,
            geometry=to_geojson_linestring(points),
            traffic_status=TrafficDataStatus.NONE,
            provider="goong",
            provider_version="v2",
            created_at=datetime.now(UTC),
        )

    async def health_check(self) -> dict[str, Any]:
        return self._health()
