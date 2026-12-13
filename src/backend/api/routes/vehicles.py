from fastapi import APIRouter

from src.backend.services.engine_tools import VEHICLE_LABELS
from src.backend.services.pricing_service import PricingService

router = APIRouter(prefix="/vehicles", tags=["vehicles"])
_pricing = PricingService()


@router.get("")
async def list_vehicles() -> list[dict[str, object]]:
    """The public vehicle catalogue used by the customer and operator screens."""
    return [
        {
            "id": vehicle_id,
            "label": VEHICLE_LABELS.get(vehicle_id, vehicle.display_name),
            "seats": vehicle.capacity,
            "base_fare": vehicle.base_fare,
            "per_km": vehicle.tiers[0].per_km,
        }
        for vehicle_id, vehicle in _pricing.catalog.vehicles.items()
    ]
