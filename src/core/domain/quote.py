"""Fare quote and booking result snapshots."""

from __future__ import annotations

import hashlib

from pydantic import BaseModel, ConfigDict, Field

from src.core.domain.types import VehicleType


class QuoteSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    quote_id: str
    pickup_place_id: str
    destination_place_id: str
    vehicle_type: VehicleType
    fare_amount: int = Field(ge=0)
    currency: str = "VND"
    distance_km: float = Field(ge=0)
    eta_minutes: int = Field(ge=0)
    expires_at: str
    estimated: bool = True

    @property
    def fingerprint(self) -> str:
        raw = ":".join(
            (
                self.quote_id,
                self.pickup_place_id,
                self.destination_place_id,
                self.vehicle_type,
                str(self.fare_amount),
            )
        )
        return hashlib.sha256(raw.encode()).hexdigest()


class BookingResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    booking_id: str
    status: str
    estimated_fare: int = Field(ge=0)
    currency: str = "VND"
    eta_minutes: int = Field(ge=0)
