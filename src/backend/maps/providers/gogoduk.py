"""GoGoDuk address geocoder.

Ported from ViOla (MIT, used with the ViOla team's permission); contract recorded in
ViOla ADR 0003. Resolution takes two calls: ``/suggest`` returns candidates without
coordinates and ``/place/resolve`` turns one ``placeId`` into a point. A candidate
without coordinates cannot be booked, so both happen before ``search`` returns.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from src.backend.maps.contracts import (
    MapProviderUnavailableError,
    PlaceCandidate,
    validate_latitude,
    validate_longitude,
)
from src.backend.maps.providers.base import GeocodingProvider
from src.backend.maps.providers.http import get_json

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.gogoduk.com/v1"
# Resolving every prediction would put that many requests in the critical path of one
# spoken turn.
_MAX_RESOLVED = 5
# The vendor documents no rate limit, but a live call answered 429 once ten resolves
# ran at once (ViOla ADR 0003). Bound concurrency across every search this adapter serves.
_DEFAULT_MAX_CONCURRENCY = 4


class GogodukGeocodingProvider(GeocodingProvider):
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "",
        timeout: float = 6.0,
        max_concurrency: int = _DEFAULT_MAX_CONCURRENCY,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("GEOCODER_API_KEY is not configured")
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")
        self._api_key = api_key
        self._base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._timeout = timeout
        self._client = client
        self._in_flight = asyncio.Semaphore(max_concurrency)

    async def _get(self, path: str, params: dict[str, str]) -> Any:
        async with self._in_flight:
            return await get_json(
                provider="gogoduk",
                base_url=self._base_url,
                path=path,
                params=params,
                headers={"X-API-Key": self._api_key},
                timeout=self._timeout,
                client=self._client,
            )

    async def search(self, query: str, *, limit: int = 5) -> list[PlaceCandidate]:
        cleaned = query.strip()
        if len(cleaned) < 2:
            return []
        body = await self._get("/suggest", {"input": cleaned})
        predictions = body.get("predictions", []) if isinstance(body, dict) else None
        if not isinstance(predictions, list):
            raise MapProviderUnavailableError("gogoduk returned malformed suggest data")
        wanted = [p for p in predictions if isinstance(p, dict) and p.get("placeId")][: min(limit, _MAX_RESOLVED)]
        if not wanted:
            return []
        resolved = await asyncio.gather(*(self._resolve(p) for p in wanted), return_exceptions=True)
        candidates = [item for item in resolved if isinstance(item, PlaceCandidate)]
        if candidates:
            return candidates  # one unresolvable place must not lose the rest
        # Every resolve failed: an outage, not "no such address".
        raise MapProviderUnavailableError("gogoduk could not resolve any suggestion")

    async def _resolve(self, prediction: dict[str, Any]) -> PlaceCandidate:
        body = await self._get("/place/resolve", {"id": str(prediction["placeId"])})
        try:
            place = body["result"]
            lat = validate_latitude(float(place["lat"]))
            lng = validate_longitude(float(place["lon"]))  # the vendor spells it "lon"
            place_id = str(place["placeId"])
        except (KeyError, TypeError, ValueError) as exc:
            raise MapProviderUnavailableError("gogoduk returned malformed place data") from exc
        text = str(prediction.get("text") or place.get("address") or place.get("name") or place_id)
        return PlaceCandidate(
            provider_place_id=place_id,
            display_name=text,
            formatted_address=str(place.get("address") or text),
            latitude=lat,
            longitude=lng,
            types=[],
            provider="gogoduk",
            provider_payload_version="v1",
        )

    async def reverse(self, latitude: float, longitude: float) -> PlaceCandidate | None:
        validate_latitude(latitude)
        validate_longitude(longitude)
        return None  # no reverse endpoint in the confirmed contract

    async def health_check(self) -> dict[str, Any]:
        return {"provider": "gogoduk", "status": "configured", "checked": False}
