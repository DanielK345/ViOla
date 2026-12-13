"""Provider factory — build the configured geocoding and routing providers.

``GEOCODING_PROVIDER`` and ``ROUTING_PROVIDER`` accept a comma-separated chain. The
first entry is tried first; an outage (timeout, HTTP error, quota) moves on to the
next, while a valid empty answer does not. ``GEOCODING_CACHE_TTL_SECONDS`` > 0
wraps the whole geocoding chain in a cache.
"""

from __future__ import annotations

from src.backend.config import Settings, get_settings
from src.backend.maps.providers.base import GeocodingProvider, RoutingProvider
from src.backend.maps.providers.composite import (
    CachingGeocodingProvider,
    FallbackGeocodingProvider,
    FallbackRoutingProvider,
)
from src.backend.maps.providers.gogoduk import GogodukGeocodingProvider
from src.backend.maps.providers.goong import GoongGeocodingProvider, GoongRoutingProvider
from src.backend.maps.providers.nominatim import NominatimProvider
from src.backend.maps.providers.osrm import OSRMProvider


def _chain(value: str) -> list[str]:
    names = [name.strip().lower() for name in value.split(",") if name.strip()]
    if not names:
        raise ValueError("provider chain must not be empty")
    return names


def _build_geocoder(name: str, s: Settings) -> GeocodingProvider:
    if name == "nominatim":
        return NominatimProvider(
            base_url=s.nominatim_base_url,
            timeout=s.map_request_timeout_seconds,
            country_code=s.map_country_code,
        )
    if name == "goong":
        return GoongGeocodingProvider(
            api_key=s.goong_api_key.get_secret_value(),
            base_url=s.goong_base_url,
            timeout=s.map_request_timeout_seconds,
        )
    if name == "gogoduk":
        return GogodukGeocodingProvider(
            api_key=s.gogoduk_api_key.get_secret_value(),
            base_url=s.gogoduk_base_url,
            timeout=s.map_request_timeout_seconds,
            max_concurrency=s.gogoduk_max_concurrency,
        )
    raise ValueError(f"Unknown geocoding provider: {name}")


def _build_router(name: str, s: Settings) -> RoutingProvider:
    if name == "osrm":
        return OSRMProvider(
            base_url=s.osrm_base_url,
            timeout=s.map_request_timeout_seconds,
            source_data_version=s.osm_data_version,
        )
    if name == "goong":
        return GoongRoutingProvider(
            api_key=s.goong_api_key.get_secret_value(),
            base_url=s.goong_base_url,
            timeout=s.map_request_timeout_seconds,
        )
    raise ValueError(f"Unknown routing provider: {name}")


def get_geocoding_provider(settings: Settings | None = None) -> GeocodingProvider:
    """Return the configured geocoding chain, cached if a TTL is set."""
    s = settings or get_settings()
    providers = [_build_geocoder(name, s) for name in _chain(s.geocoding_provider)]
    chain = providers[-1]
    for provider in reversed(providers[:-1]):
        chain = FallbackGeocodingProvider(provider, chain)
    if s.geocoding_cache_ttl_seconds > 0:
        return CachingGeocodingProvider(
            chain,
            ttl_seconds=s.geocoding_cache_ttl_seconds,
            max_entries=s.geocoding_cache_max_entries,
        )
    return chain


def get_routing_provider(settings: Settings | None = None) -> RoutingProvider:
    """Return the configured routing chain."""
    s = settings or get_settings()
    providers = [_build_router(name, s) for name in _chain(s.routing_provider)]
    chain = providers[-1]
    for provider in reversed(providers[:-1]):
        chain = FallbackRoutingProvider(provider, chain)
    return chain
