"""Route line for the map: geometry only, never a price.

The widget draws the line between the two points it already has from the snapshot.
Prices come from the quote the engine issued, so this endpoint takes raw coordinates
without letting a client influence a fare.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.backend.maps.contracts import MapsDomainError, RouteNotFoundError
from src.backend.maps.providers.base import RoutingProvider
from src.backend.maps.service_area import ServiceAreaChecker


class RoutePreviewError(Exception):
    def __init__(self, code: str, message: str, *, status: int) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


@dataclass(frozen=True)
class Point:
    lat: float
    lng: float


class RoutePreviewService:
    def __init__(self, router: RoutingProvider, area: ServiceAreaChecker | None = None) -> None:
        self._router = router
        self._area = area

    def _check(self, point: Point, label: str) -> None:
        if not (-90 <= point.lat <= 90 and -180 <= point.lng <= 180):
            raise RoutePreviewError("INVALID_COORDINATES", f"Toạ độ {label} không hợp lệ.", status=422)
        if self._area is not None and not self._area.check(point.lat, point.lng).serviceable:
            raise RoutePreviewError("OUT_OF_SERVICE_AREA", f"Điểm {label} nằm ngoài khu vực phục vụ.", status=422)

    async def preview(self, pickup: Point, destination: Point) -> dict[str, Any]:
        self._check(pickup, "đón")
        self._check(destination, "đến")
        try:
            route = await self._router.route(pickup.lat, pickup.lng, destination.lat, destination.lng)
        except RouteNotFoundError as exc:
            raise RoutePreviewError("ROUTE_NOT_FOUND", "Chưa tìm được đường đi giữa hai điểm.", status=422) from exc
        except MapsDomainError as exc:
            status = 503 if exc.retryable else 422
            raise RoutePreviewError("ROUTING_UNAVAILABLE", "Dịch vụ chỉ đường đang không phản hồi.", status=status) from exc
        return {
            "geometry": route.geometry,
            "distance_meters": route.distance_meters,
            "duration_seconds": route.duration_seconds,
            "provider": route.provider,
        }
