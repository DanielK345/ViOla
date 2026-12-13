"""Pricing from a measured route, and the gazetteer's role as an alias layer."""

from __future__ import annotations

import pytest

from src.backend.services.place_search_service import canonical_place_name
from src.backend.services.pricing_service import PricingService, estimate_distance_km


def test_a_measured_distance_replaces_the_demo_estimate() -> None:
    service = PricingService()
    quote = service.estimate_fare_for_route(
        pickup_place_id="a", destination_place_id="b", vehicle_type="CAR_4", distance_km=8.46, duration_minutes=19
    )
    assert quote["distance_km"] == 8.5
    assert quote["eta_minutes"] == 19
    assert quote["distance_source"] == "route"
    assert quote["distance_km"] != estimate_distance_km("a", "b")


def test_a_longer_route_costs_more_and_gets_a_new_estimate_id() -> None:
    service = PricingService()

    def quote(distance_km: float) -> dict[str, object]:
        return service.estimate_fare_for_route(
            pickup_place_id="a", destination_place_id="b", vehicle_type="CAR_7", distance_km=distance_km
        )

    short, long = quote(5.0), quote(18.0)
    assert short["fare_amount"] < long["fare_amount"]  # type: ignore[operator]
    assert short["estimate_id"] != long["estimate_id"]
    assert quote(5.0)["estimate_id"] == short["estimate_id"]  # same route, same id


def test_eta_falls_back_to_the_average_speed_when_no_duration_is_given() -> None:
    quote = PricingService().estimate_fare_for_route(
        pickup_place_id="a", destination_place_id="b", vehicle_type="MOTORBIKE", distance_km=12.0
    )
    assert quote["eta_minutes"] == 30  # 12 km at 24 km/h


@pytest.mark.parametrize("distance", [0, -1.0])
def test_a_non_positive_route_distance_is_refused(distance: float) -> None:
    with pytest.raises(ValueError):
        PricingService().estimate_fare_for_route(
            pickup_place_id="a", destination_place_id="b", vehicle_type="CAR_4", distance_km=distance
        )


def test_the_legacy_estimate_is_untouched() -> None:
    quote = PricingService().estimate_fare(pickup_place_id="a", destination_place_id="b", vehicle_type="CAR_4")
    assert "distance_source" not in quote
    assert quote["distance_km"] == estimate_distance_km("a", "b")


def test_the_gazetteer_names_what_the_customer_meant() -> None:
    assert canonical_place_name("vinuni") == "VinUni"
    assert canonical_place_name("  VinUniversity ") == "VinUni"  # casing and spacing are normalised away


@pytest.mark.parametrize("query", ["", "   ", "một địa chỉ không có trong dữ liệu mẫu 12345"])
def test_unknown_or_empty_queries_pass_through_to_the_geocoder(query: str) -> None:
    assert canonical_place_name(query) is None
