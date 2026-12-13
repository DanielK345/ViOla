"""Decorators over geocoding and routing providers: fallback and caching.

Ported from ViOla's ``FallbackGeocoder`` and ``CachingGeocoder``. Two rules carry over:

* a valid empty result is an answer, not an outage, so it never triggers the fallback
  and never spends the fallback's quota;
* failures are never cached, so a blip does not become an outage.
"""

from __future__ import annotations

import copy
import logging
import re
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from src.backend.maps.contracts import (
    MapProviderTimeoutError,
    MapProviderUnavailableError,
    PlaceCandidate,
    RouteProviderUnavailableError,
    RouteResult,
)
from src.backend.maps.providers.base import GeocodingProvider, RoutingProvider

logger = logging.getLogger(__name__)

_GEOCODING_OUTAGE = (MapProviderUnavailableError, MapProviderTimeoutError)
_ROUTING_OUTAGE = (RouteProviderUnavailableError, MapProviderUnavailableError, MapProviderTimeoutError)
DEFAULT_TTL_SECONDS = 3600.0
DEFAULT_MAX_ENTRIES = 512
_WHITESPACE = re.compile(r"\s+")


def normalise(query: str) -> str:
    """Cache key: collapse whitespace and case, but keep Vietnamese diacritics.

    "Hồ Gươm" and "Ho Guom" are different strings to a provider. Merging them here
    would decide on its behalf, which is the inference this layer exists to avoid.
    """

    return _WHITESPACE.sub(" ", query).strip().casefold()


class FallbackGeocodingProvider(GeocodingProvider):
    def __init__(self, primary: GeocodingProvider, fallback: GeocodingProvider) -> None:
        self.primary = primary
        self.fallback = fallback

    async def search(self, query: str, *, limit: int = 5) -> list[PlaceCandidate]:
        try:
            return await self.primary.search(query, limit=limit)
        except _GEOCODING_OUTAGE as exc:
            logger.warning("geocoder.fallback op=search error=%s", type(exc).__name__)
            return await self.fallback.search(query, limit=limit)

    async def reverse(self, latitude: float, longitude: float) -> PlaceCandidate | None:
        try:
            found = await self.primary.reverse(latitude, longitude)
        except _GEOCODING_OUTAGE as exc:
            logger.warning("geocoder.fallback op=reverse error=%s", type(exc).__name__)
            return await self.fallback.reverse(latitude, longitude)
        return found if found is not None else await self.fallback.reverse(latitude, longitude)

    async def health_check(self) -> dict[str, Any]:
        primary = await self.primary.health_check()
        fallback = await self.fallback.health_check()
        return {
            "provider": "fallback",
            "status": primary.get("status", "unknown"),
            "primary": primary,
            "fallback": fallback,
        }


class FallbackRoutingProvider(RoutingProvider):
    def __init__(self, primary: RoutingProvider, fallback: RoutingProvider) -> None:
        self.primary = primary
        self.fallback = fallback

    async def route(
        self, pickup_lat: float, pickup_lon: float, dest_lat: float, dest_lon: float, *, profile: str = "driving"
    ) -> RouteResult:
        try:
            return await self.primary.route(pickup_lat, pickup_lon, dest_lat, dest_lon, profile=profile)
        except _ROUTING_OUTAGE as exc:
            logger.warning("router.fallback error=%s", type(exc).__name__)
            return await self.fallback.route(pickup_lat, pickup_lon, dest_lat, dest_lon, profile=profile)

    async def health_check(self) -> dict[str, Any]:
        primary = await self.primary.health_check()
        fallback = await self.fallback.health_check()
        return {
            "provider": "fallback",
            "status": primary.get("status", "unknown"),
            "primary": primary,
            "fallback": fallback,
        }


class CachingGeocodingProvider(GeocodingProvider):
    """Remember ``search`` answers, with a lifetime and a size cap. ``reverse`` is not cached."""

    def __init__(
        self,
        inner: GeocodingProvider,
        *,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be greater than 0")
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        self._inner = inner
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._now = now
        self._entries: OrderedDict[tuple[str, int], tuple[float, list[PlaceCandidate]]] = OrderedDict()
        self._hits = 0
        self._misses = 0

    def stats(self) -> dict[str, int]:
        return {"hits": self._hits, "misses": self._misses, "entries": len(self._entries)}

    async def search(self, query: str, *, limit: int = 5) -> list[PlaceCandidate]:
        key = (normalise(query), limit)
        now = self._now()
        cached = self._entries.get(key)
        if cached is not None:
            expires_at, candidates = cached
            if now < expires_at:
                self._entries.move_to_end(key)
                self._hits += 1
                return [copy.copy(c) for c in candidates]  # callers may reorder or trim
            del self._entries[key]
        candidates = await self._inner.search(query, limit=limit)  # failures propagate, uncached
        self._misses += 1
        self._entries[key] = (now + self._ttl, [copy.copy(c) for c in candidates])
        self._entries.move_to_end(key)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)
        return candidates

    async def reverse(self, latitude: float, longitude: float) -> PlaceCandidate | None:
        return await self._inner.reverse(latitude, longitude)

    async def health_check(self) -> dict[str, Any]:
        return await self._inner.health_check()
