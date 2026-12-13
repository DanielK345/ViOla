"""Provider chains from settings, readiness checks and the rule that map keys stay server-side."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.backend.config import Settings
from src.backend.maps.providers.composite import (
    CachingGeocodingProvider,
    FallbackGeocodingProvider,
    FallbackRoutingProvider,
)
from src.backend.maps.providers.factory import get_geocoding_provider, get_routing_provider
from src.backend.maps.providers.gogoduk import GogodukGeocodingProvider
from src.backend.maps.providers.goong import GoongGeocodingProvider, GoongRoutingProvider
from src.backend.maps.providers.nominatim import NominatimProvider
from src.backend.maps.providers.osrm import OSRMProvider

ROOT = Path(__file__).resolve().parents[2]


def settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_the_default_stack_is_unchanged() -> None:
    assert isinstance(get_geocoding_provider(settings()), NominatimProvider)
    assert isinstance(get_routing_provider(settings()), OSRMProvider)


def test_a_comma_separated_list_builds_a_fail_over_chain_in_order() -> None:
    config = settings(geocoding_provider="goong, gogoduk,nominatim", goong_api_key="g", gogoduk_api_key="d")
    chain = get_geocoding_provider(config)

    assert isinstance(chain, FallbackGeocodingProvider)
    assert isinstance(chain.primary, GoongGeocodingProvider)
    assert isinstance(chain.fallback, FallbackGeocodingProvider)
    assert isinstance(chain.fallback.primary, GogodukGeocodingProvider)
    assert isinstance(chain.fallback.fallback, NominatimProvider)


def test_a_cache_ttl_wraps_the_whole_chain() -> None:
    config = settings(geocoding_provider="goong,nominatim", goong_api_key="g", geocoding_cache_ttl_seconds=600)
    cached = get_geocoding_provider(config)
    assert isinstance(cached, CachingGeocodingProvider)
    assert not isinstance(get_geocoding_provider(settings(geocoding_provider="nominatim")), CachingGeocodingProvider)


def test_routing_chain_prefers_goong_then_osrm() -> None:
    chain = get_routing_provider(settings(routing_provider="goong,osrm", goong_api_key="g"))
    assert isinstance(chain, FallbackRoutingProvider)
    assert isinstance(chain.primary, GoongRoutingProvider)
    assert isinstance(chain.fallback, OSRMProvider)


def test_unknown_or_empty_provider_names_fail_loudly() -> None:
    with pytest.raises(ValueError, match="Unknown geocoding provider"):
        get_geocoding_provider(settings(geocoding_provider="nominatim,mapbox"))
    with pytest.raises(ValueError, match="Unknown routing provider"):
        get_routing_provider(settings(routing_provider="google"))
    with pytest.raises(ValueError, match="empty"):
        get_geocoding_provider(settings(geocoding_provider=" , "))


def test_a_chain_naming_goong_without_a_key_fails_at_build_time() -> None:
    with pytest.raises(ValueError, match="GOONG_API_KEY"):
        get_geocoding_provider(settings(geocoding_provider="goong,nominatim"))


def test_production_readiness_requires_the_keys_of_the_chosen_providers() -> None:
    base = {"app_env": "production", "geocoding_provider": "goong,gogoduk", "routing_provider": "goong,osrm"}
    errors = settings(**base).production_readiness_errors()
    assert "GOONG_API_KEY_REQUIRED" in errors and "GOGODUK_API_KEY_REQUIRED" in errors

    errors = settings(**base, goong_api_key="g", gogoduk_api_key="d").production_readiness_errors()
    assert "GOONG_API_KEY_REQUIRED" not in errors and "GOGODUK_API_KEY_REQUIRED" not in errors


def test_secret_keys_do_not_appear_in_the_settings_repr() -> None:
    assert "very-secret" not in repr(settings(goong_api_key="very-secret", gogoduk_api_key="very-secret"))


# Goong's Maptiles key is the one key meant for the browser: it only loads tiles and the Goong dashboard
# restricts it to our referrers. It is a different credential from GOONG_API_KEY (REST), which stays server-side.
PUBLIC_BROWSER_KEY = "VITE_GOONG_MAPTILES_KEY"
_BROWSER_KEY_NAMES = re.compile(r"VITE_[A-Z0-9_]*(GOONG|GOGODUK|GEOCODER|MAPS?_API|API_KEY|SECRET|TOKEN)", re.IGNORECASE)
_BROWSER_KEY_ACCESS = re.compile(r"import\.meta\.env\.VITE_[A-Z0-9_]*(GOONG|GOGODUK|API_KEY|SECRET)")


def _without_public_key(text: str) -> str:
    """Drop exactly the allowed name; any other variable, even one that merely starts with it, still counts."""
    return re.sub(rf"\b{PUBLIC_BROWSER_KEY}\b", "", text)


def test_only_the_goong_maptiles_key_may_use_a_vite_name() -> None:
    assert not _BROWSER_KEY_NAMES.search(_without_public_key("VITE_GOONG_MAPTILES_KEY=abc"))
    assert not _BROWSER_KEY_ACCESS.search(_without_public_key("import.meta.env.VITE_GOONG_MAPTILES_KEY?.trim()"))
    for forbidden in (
        "VITE_GOONG_API_KEY=abc",
        "VITE_GOONG_MAPTILES_KEY_BACKUP=abc",
        "VITE_GOONG_REST_KEY=abc",
        "VITE_GOGODUK_API_KEY=abc",
        "VITE_MAPS_API=abc",
    ):
        assert _BROWSER_KEY_NAMES.search(_without_public_key(forbidden)), forbidden
    assert _BROWSER_KEY_ACCESS.search(_without_public_key("import.meta.env.VITE_GOONG_API_KEY"))


def test_map_keys_never_reach_the_browser_bundle_configuration() -> None:
    """Anything named VITE_* is inlined into the shipped JavaScript."""
    leaked: list[str] = []
    candidates = [*ROOT.glob(".env*"), *ROOT.glob("docker-compose*.yml"), *(ROOT / ".github").rglob("*.yml")]
    candidates += [*(ROOT / "src" / "frontend").glob(".env*"), ROOT / "src" / "frontend" / "Dockerfile"]
    for path in candidates:
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
            if _BROWSER_KEY_NAMES.search(_without_public_key(line)):
                leaked.append(f"{path.relative_to(ROOT)}:{number}")
    source = ROOT / "src" / "frontend" / "src"
    for path in source.rglob("*"):
        if path.suffix in {".ts", ".tsx"} and path.is_file():
            text = path.read_text(encoding="utf-8", errors="ignore")
            if _BROWSER_KEY_ACCESS.search(_without_public_key(text)):
                leaked.append(str(path.relative_to(ROOT)))
    assert not leaked, "map or API keys must stay backend-only: " + ", ".join(leaked)
