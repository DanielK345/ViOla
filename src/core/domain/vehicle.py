"""Vehicle type ordering, labels and option details."""

from __future__ import annotations

from src.core.domain.types import VehicleType

VEHICLE_TYPE_ORDER: tuple[VehicleType, ...] = (
    "MOTORBIKE",
    "CAR_4",
    "CAR_7",
    "LUXURY",
)


_VEHICLE_SPOKEN_LABELS: dict[VehicleType, str] = {
    "MOTORBIKE": "xe máy",
    "CAR_4": "xe ô tô bốn chỗ",
    "CAR_7": "xe ô tô bảy chỗ",
    "LUXURY": "xe cao cấp",
}


_VEHICLE_OPTION_DETAILS: dict[VehicleType, str] = {
    "MOTORBIKE": "Tối đa một hành khách",
    "CAR_4": "Tối đa bốn hành khách",
    "CAR_7": "Tối đa bảy hành khách",
    "LUXURY": "Dòng xe cao cấp",
}


def vehicle_spoken_label(vehicle_type: VehicleType | None) -> str | None:
    """Return a Vietnamese label suitable for TTS, never a domain enum."""

    return _VEHICLE_SPOKEN_LABELS.get(vehicle_type) if vehicle_type else None
